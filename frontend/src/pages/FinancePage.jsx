import { useEffect, useState } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { api } from '../services/api';

function messageOf(error) {
  const detail = error?.data?.detail;
  if (typeof detail === 'string') return detail;
  return error?.data?.error?.message || error?.message || 'Request failed';
}

export default function FinancePage() {
  const { user } = useAuth();
  const [branchId, setBranchId] = useState(user?.branch_id || '');
  const [currency, setCurrency] = useState('MMK');
  const [accounts, setAccounts] = useState([]);
  const [rows, setRows] = useState([]);
  const [debitAccount, setDebitAccount] = useState('');
  const [creditAccount, setCreditAccount] = useState('');
  const [amount, setAmount] = useState('');
  const [description, setDescription] = useState('');
  const [accountCode, setAccountCode] = useState('');
  const [accountName, setAccountName] = useState('');
  const [accountType, setAccountType] = useState('asset');
  const [entryNumber, setEntryNumber] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (user?.branch_id) setBranchId((current) => current || user.branch_id);
  }, [user?.branch_id]);

  const loadAccounts = async () => {
    try {
      const result = await api.listFinanceAccounts();
      setAccounts(result);
      if (result.length > 0) {
        setDebitAccount((current) => current || result[0].id);
        setCreditAccount((current) => current || result.find((item) => item.id !== result[0].id)?.id || '');
      }
    } catch (requestError) {
      setError(messageOf(requestError));
    }
  };

  const loadTrialBalance = async (event) => {
    event?.preventDefault();
    if (!branchId) {
      setError('Enter the branch ID for this trial balance.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const result = await api.getTrialBalance({ branch_id: branchId, currency });
      setRows(result.rows || []);
    } catch (requestError) {
      setError(messageOf(requestError));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAccounts();
  }, []);

  const addAccount = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError('');
    try {
      await api.createFinanceAccount({
        code: accountCode,
        name: accountName,
        account_type: accountType,
        allow_posting: true,
      });
      setAccountCode('');
      setAccountName('');
      await loadAccounts();
    } catch (requestError) {
      setError(messageOf(requestError));
    } finally {
      setLoading(false);
    }
  };

  const postJournal = async (event) => {
    event.preventDefault();
    const value = Number(amount);
    if (!branchId || !description.trim() || !Number.isFinite(value) || value <= 0) {
      setError('Provide a branch, description and positive journal amount.');
      return;
    }
    if (!debitAccount || !creditAccount || debitAccount === creditAccount) {
      setError('Choose two different accounts for the debit and credit.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const result = await api.createFinanceJournal({
        branch_id: branchId,
        currency,
        description,
        lines: [
          { account_id: debitAccount, debit: value.toFixed(2), credit: '0' },
          { account_id: creditAccount, debit: '0', credit: value.toFixed(2) },
        ],
      }, window.crypto.randomUUID());
      setEntryNumber(result.entry_no);
      setAmount('');
      setDescription('');
      await loadTrialBalance();
    } catch (requestError) {
      setError(messageOf(requestError));
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="space-y-6">
      <header>
        <p className="eyebrow">Accounting</p>
        <h1 className="text-2xl font-bold text-gray-900">Finance</h1>
        <p className="subtitle">Chart of accounts, double-entry journals and branch trial balance.</p>
      </header>

      {error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {entryNumber && <p className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">Journal {entryNumber} posted successfully.</p>}

      <form onSubmit={loadTrialBalance} className="card grid gap-3 md:grid-cols-3">
        <label className="text-sm font-medium">
          Branch ID
          <input value={branchId} onChange={(event) => setBranchId(event.target.value)} required className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
        </label>
        <label className="text-sm font-medium">
          Currency
          <select value={currency} onChange={(event) => setCurrency(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal">
            <option value="MMK">MMK</option><option value="USD">USD</option><option value="THB">THB</option>
          </select>
        </label>
        <button disabled={loading} className="self-end rounded-md bg-blue-700 px-4 py-2 font-medium text-white hover:bg-blue-800 disabled:opacity-50">
          Load trial balance
        </button>
      </form>

      <div className="grid gap-6 xl:grid-cols-2">
        <form onSubmit={postJournal} className="card space-y-3">
          <h2 className="text-lg font-semibold">Post balanced journal</h2>
          <label className="block text-sm font-medium">
            Description
            <input value={description} onChange={(event) => setDescription(event.target.value)} required maxLength={500} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
          <label className="block text-sm font-medium">
            Debit account
            <select value={debitAccount} onChange={(event) => setDebitAccount(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal">
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium">
            Credit account
            <select value={creditAccount} onChange={(event) => setCreditAccount(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal">
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium">
            Amount ({currency})
            <input type="number" min="0.01" step="0.01" value={amount} onChange={(event) => setAmount(event.target.value)} required className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
          <button disabled={loading || accounts.length < 2} className="w-full rounded-md bg-emerald-700 px-4 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50">
            {loading ? 'Posting…' : 'Post journal'}
          </button>
        </form>

        <form onSubmit={addAccount} className="card space-y-3">
          <h2 className="text-lg font-semibold">Add account</h2>
          <label className="block text-sm font-medium">
            Account code
            <input value={accountCode} onChange={(event) => setAccountCode(event.target.value)} required maxLength={32} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
          <label className="block text-sm font-medium">
            Account name
            <input value={accountName} onChange={(event) => setAccountName(event.target.value)} required maxLength={160} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
          <label className="block text-sm font-medium">
            Account type
            <select value={accountType} onChange={(event) => setAccountType(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal">
              <option value="asset">Asset</option><option value="liability">Liability</option><option value="equity">Equity</option><option value="revenue">Revenue</option><option value="expense">Expense</option>
            </select>
          </label>
          <button disabled={loading} className="w-full rounded-md border border-gray-300 px-4 py-2 font-medium hover:bg-gray-50 disabled:opacity-50">Create account</button>
        </form>
      </div>

      <section className="card">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Trial balance</h2>
          <span className="text-sm text-gray-500">{rows.length} accounts · {currency}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead><tr className="border-b text-gray-500"><th className="py-2">Code</th><th>Account</th><th className="text-right">Debit</th><th className="text-right">Credit</th><th className="text-right">Net debit</th><th className="text-right">Net credit</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.account_id} className="border-b last:border-0">
                  <td className="py-2">{row.code}</td><td>{row.name}</td>
                  <td className="text-right">{row.debit}</td><td className="text-right">{row.credit}</td>
                  <td className="text-right">{row.net_debit}</td><td className="text-right">{row.net_credit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </section>
  );
}
