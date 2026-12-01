import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { api } from '../services/api';

function messageOf(error) {
  const detail = error?.data?.detail;
  if (typeof detail === 'string') return detail;
  return error?.data?.error?.message || error?.message || 'Request failed';
}

export default function POSPage() {
  const { user } = useAuth();
  const [branchId, setBranchId] = useState(user?.branch_id || '');
  const [warehouseId, setWarehouseId] = useState('');
  const [search, setSearch] = useState('');
  const [barcode, setBarcode] = useState('');
  const [quantity, setQuantity] = useState('1');
  const [products, setProducts] = useState([]);
  const [cart, setCart] = useState([]);
  const [paymentMethod, setPaymentMethod] = useState('cash');
  const [paymentAmount, setPaymentAmount] = useState('');
  const [receipt, setReceipt] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (user?.branch_id) setBranchId((current) => current || user.branch_id);
  }, [user?.branch_id]);

  const total = useMemo(
    () => cart.reduce((sum, item) => sum + Number(item.sale_price) * item.quantity, 0),
    [cart],
  );

  const loadCatalog = async (event) => {
    event?.preventDefault();
    if (!branchId || !warehouseId) {
      setError('Enter both the authorized branch ID and warehouse ID.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const result = await api.listPosCatalog({
        branch_id: branchId,
        warehouse_id: warehouseId,
        search: search.trim(),
        barcode: barcode.trim(),
      });
      setProducts(result);
    } catch (requestError) {
      setError(messageOf(requestError));
    } finally {
      setLoading(false);
    }
  };

  const addToCart = (product) => {
    const requested = Number(quantity);
    if (!Number.isFinite(requested) || requested <= 0) {
      setError('Quantity must be greater than zero.');
      return;
    }
    setCart((current) => {
      const existing = current.find((item) => item.id === product.id);
      if (existing) {
        return current.map((item) => (
          item.id === product.id
            ? { ...item, quantity: item.quantity + requested }
            : item
        ));
      }
      return [...current, { ...product, quantity: requested }];
    });
    setError('');
  };

  const checkout = async (event) => {
    event.preventDefault();
    if (!branchId || !warehouseId || cart.length === 0) {
      setError('Select a branch, warehouse and at least one product.');
      return;
    }
    const paid = paymentAmount.trim() === '' ? total : Number(paymentAmount);
    if (!Number.isFinite(paid) || paid < 0 || paid > total) {
      setError('Payment must be zero or a valid amount not greater than the sale total.');
      return;
    }

    setLoading(true);
    setError('');
    try {
      const payload = {
        branch_id: branchId,
        warehouse_id: warehouseId,
        currency: 'MMK',
        lines: cart.map((item) => ({
          product_id: item.id,
          quantity: String(item.quantity),
        })),
        payments: paid > 0
          ? [{ method: paymentMethod, amount: paid.toFixed(2), currency: 'MMK' }]
          : [],
      };
      const result = await api.checkoutPos(payload, window.crypto.randomUUID());
      const savedReceipt = await api.getPosReceipt(result.invoice_id, branchId);
      setReceipt(savedReceipt);
      setCart([]);
      setPaymentAmount('');
      await loadCatalog();
    } catch (requestError) {
      setError(messageOf(requestError));
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="space-y-6">
      <header>
        <p className="eyebrow">Point of sale</p>
        <h1 className="text-2xl font-bold text-gray-900">POS checkout</h1>
        <p className="subtitle">Live catalog, stock-aware checkout, payment capture and receipt.</p>
      </header>

      {error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}

      <form onSubmit={loadCatalog} className="card grid gap-3 md:grid-cols-2">
        <label className="text-sm font-medium">
          Branch ID
          <input value={branchId} onChange={(event) => setBranchId(event.target.value)} required className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
        </label>
        <label className="text-sm font-medium">
          Warehouse ID
          <input value={warehouseId} onChange={(event) => setWarehouseId(event.target.value)} required className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
        </label>
        <label className="text-sm font-medium">
          Product or SKU
          <input value={search} onChange={(event) => setSearch(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" placeholder="Search catalog" />
        </label>
        <label className="text-sm font-medium">
          Barcode
          <input value={barcode} onChange={(event) => setBarcode(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" placeholder="Scan or enter barcode" />
        </label>
        <button disabled={loading} className="rounded-md bg-blue-700 px-4 py-2 font-medium text-white hover:bg-blue-800 disabled:opacity-50 md:col-span-2">
          {loading ? 'Loading…' : 'Load catalog'}
        </button>
      </form>

      <div className="grid gap-6 xl:grid-cols-5">
        <div className="card xl:col-span-3">
          <h2 className="mb-4 text-lg font-semibold">Available products</h2>
          {products.length === 0 ? (
            <p className="text-sm text-gray-500">Load the authorized warehouse catalog to begin.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead><tr className="border-b text-gray-500"><th className="py-2">Product</th><th>SKU</th><th className="text-right">Price</th><th className="text-right">Stock</th><th /></tr></thead>
                <tbody>
                  {products.map((product) => (
                    <tr key={product.id} className="border-b last:border-0">
                      <td className="py-3 font-medium">{product.name}</td>
                      <td>{product.sku}</td>
                      <td className="text-right">{product.sale_price} MMK</td>
                      <td className="text-right">{product.available_quantity}</td>
                      <td className="text-right"><button type="button" onClick={() => addToCart(product)} className="text-blue-700 hover:underline">Add</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <label className="mt-4 block max-w-xs text-sm font-medium">
            Quantity to add
            <input type="number" min="0.001" step="0.001" value={quantity} onChange={(event) => setQuantity(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
        </div>

        <form onSubmit={checkout} className="card space-y-4 xl:col-span-2">
          <h2 className="text-lg font-semibold">Current sale</h2>
          {cart.length === 0 ? <p className="text-sm text-gray-500">No items in the cart.</p> : (
            <ul className="divide-y">
              {cart.map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span>{item.name} × {item.quantity}</span>
                  <span className="font-medium">{(Number(item.sale_price) * item.quantity).toFixed(2)}</span>
                  <button type="button" onClick={() => setCart((current) => current.filter((row) => row.id !== item.id))} className="text-red-600">Remove</button>
                </li>
              ))}
            </ul>
          )}
          <div className="border-t pt-3 text-right text-xl font-bold">{total.toFixed(2)} MMK</div>
          <label className="block text-sm font-medium">
            Payment method
            <select value={paymentMethod} onChange={(event) => setPaymentMethod(event.target.value)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal">
              <option value="cash">Cash</option>
              <option value="kbzpay">KBZPay</option>
              <option value="bank_transfer">Bank transfer</option>
              <option value="card">Card</option>
            </select>
          </label>
          <label className="block text-sm font-medium">
            Amount received (MMK)
            <input type="number" min="0" step="0.01" value={paymentAmount} onChange={(event) => setPaymentAmount(event.target.value)} placeholder={total.toFixed(2)} className="mt-1 w-full rounded-md border border-gray-300 p-2 font-normal" />
          </label>
          <button disabled={loading || cart.length === 0} className="w-full rounded-md bg-emerald-700 px-4 py-3 font-semibold text-white hover:bg-emerald-800 disabled:opacity-50">
            {loading ? 'Processing…' : 'Complete checkout'}
          </button>
        </form>
      </div>

      {receipt && (
        <section className="card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">Receipt · {receipt.invoice_no}</h2>
            <span className="text-sm text-gray-500">{receipt.status}</span>
          </div>
          {receipt.lines.map((line, index) => (
            <div key={`${line.product_id}-${index}`} className="flex justify-between border-b py-2 text-sm">
              <span>{line.name} × {line.quantity}</span><span>{line.line_total} {receipt.currency}</span>
            </div>
          ))}
          <p className="text-right font-bold">Total {receipt.total} {receipt.currency}</p>
          <p className="text-right text-sm text-gray-600">Paid {receipt.paid} · Balance {receipt.balance}</p>
        </section>
      )}
    </section>
  );
}
