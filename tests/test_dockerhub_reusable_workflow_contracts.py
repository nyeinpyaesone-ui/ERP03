"""Contract tests for the shared Docker Hub signing workflow."""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_workflow(path: str):
    return yaml.load((ROOT / path).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


class ReusableDockerHubCosignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = load_workflow(".github/workflows/reusable-dockerhub-cosign.yml")
        cls.job = cls.workflow["jobs"]["sign-and-verify"]
        cls.steps = cls.job["steps"]

    def named(self, name):
        found = [step for step in self.steps if step.get("name") == name]
        self.assertEqual(len(found), 1, f"Expected exactly one step named {name}")
        return found[0]

    def test_workflow_is_reusable_and_accepts_only_explicit_image_digest_inputs(self):
        call = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(set(call), {"image_ref", "digest"})
        self.assertEqual(call["image_ref"]["type"], "string")
        self.assertEqual(call["digest"]["type"], "string")
        self.assertEqual(call["image_ref"]["required"], "true")
        self.assertEqual(call["digest"]["required"], "true")

    def test_signing_job_uses_dedicated_environment_and_minimal_oidc_permissions(self):
        self.assertEqual(self.job["environment"], "Docker1")
        self.assertEqual(
            self.job["permissions"],
            {"contents": "read", "id-token": "write", "packages": "write"},
        )
        self.assertEqual(self.job["env"]["IMAGE_REF"], "${{ inputs.image_ref }}")
        self.assertEqual(self.job["env"]["DIGEST"], "${{ inputs.digest }}")
        self.assertEqual(self.job["env"]["COSIGN_REPOSITORY"], "ghcr.io/${{ github.repository_owner }}/erp03-signatures")

    def test_registry_compatibility_is_applied_to_both_sign_and_verify(self):
        sign = self.named("Sign Docker Hub image digest with signature stored in GHCR")
        verify = self.named("Verify Docker Hub image signature from GHCR and GitHub OIDC identity")
        self.assertEqual(sign["env"]["COSIGN_DOCKER_MEDIA_TYPES"], "1")
        self.assertEqual(verify["env"]["COSIGN_DOCKER_MEDIA_TYPES"], "1")
        self.assertIn("cosign sign --yes", sign["run"])
        self.assertEqual(sign["env"]["COSIGN_REPOSITORY"], "${{ env.COSIGN_REPOSITORY }}")
        self.assertEqual(verify["env"]["COSIGN_REPOSITORY"], "${{ env.COSIGN_REPOSITORY }}")
        self.assertTrue(any(step.get("name") == "Log in to GHCR for external signature storage" for step in self.steps))
        self.assertIn("cosign verify", verify["run"])
        self.assertIn("certificate-oidc-issuer", verify["run"])
        self.assertEqual(
            verify["env"]["CERTIFICATE_IDENTITY"],
            "https://github.com/${{ github.repository }}/.github/workflows/reusable-dockerhub-cosign.yml@${{ github.ref }}",
        )

    def test_cosign_and_docker_login_actions_are_pinned(self):
        for step in self.steps:
            action = step.get("uses")
            if action:
                with self.subTest(action=action):
                    self.assertRegex(
                        action.rsplit("@", 1)[-1],
                        re.compile(r"^[0-9a-fA-F]{40}$"),
                    )
        cosign = self.named("Install Cosign")
        self.assertEqual(cosign["with"]["cosign-release"], "v3.1.4")

    def test_workflow_allowlists_erp03_images_and_validates_digest_before_signing(self):
        validation = self.named("Validate immutable image reference and registry credentials")
        self.assertIn("docker.io/$DOCKERHUB_USERNAME/erp03-backend", validation["run"])
        self.assertIn("docker.io/$DOCKERHUB_USERNAME/erp03-frontend", validation["run"])
        self.assertIn("Only the ERP03 backend and frontend", validation["run"])
        self.assertIn("^sha256:[a-f0-9]{64}$", validation["run"])
        self.assertIn("DOCKERHUB_TOKEN", validation["env"])

    def test_backend_and_frontend_call_the_same_reusable_signing_workflow(self):
        cases = (
            (
                ".github/workflows/docker-publish.yml",
                "sign-verify-backend-dockerhub",
                "mirror-backend-dockerhub",
            ),
            (
                ".github/workflows/container.yml",
                "sign-verify-frontend-dockerhub",
                "mirror-frontend-dockerhub",
            ),
        )
        for path, job_name, mirror_job in cases:
            with self.subTest(path=path):
                workflow = load_workflow(path)
                caller = workflow["jobs"][job_name]
                self.assertEqual(
                    caller["uses"],
                    "./.github/workflows/reusable-dockerhub-cosign.yml",
                )
                self.assertEqual(caller["needs"], mirror_job)
                self.assertNotIn("secrets", caller)
                self.assertEqual(
                    caller["with"]["digest"],
                    "${{ needs." + mirror_job + ".outputs.digest }}",
                )
                self.assertEqual(
                    caller["with"]["image_ref"],
                    "${{ needs." + mirror_job + ".outputs.image_ref }}",
                )
                outputs = workflow["jobs"][mirror_job]["outputs"]
                self.assertEqual(outputs["digest"], "${{ steps.build-and-push.outputs.digest }}")
                self.assertEqual(outputs["image_ref"], "${{ steps.image-ref.outputs.image_ref }}")


if __name__ == "__main__":
    unittest.main()
