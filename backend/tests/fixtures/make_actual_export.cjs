// Erzeugt mit dem offiziellen Actual-Paket einen echten Export mit erfundenen Daten.
//   npm i @actual-app/api && node make_actual_export.cjs ziel.zip
const api = require('@actual-app/api');
const fs = require('fs'), os = require('os'), path = require('path');
(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'actual-'));
  const { send } = await api.init({ dataDir: dir });
  await send('create-budget', { budgetName: 'Testbudget', testMode: false, avoidUpload: true });
  const groups = await api.getCategoryGroups();
  const exp = groups.find(g => !g.is_income), inc = groups.find(g => g.is_income);
  const cat = {};
  for (const n of ['Lebensmittel', 'Miete & Wohnen', 'Tanken', 'Freizeit', 'Hund'])
    cat[n] = await api.createCategory({ name: n, group_id: exp.id });
  cat['Gehalt'] = await api.createCategory({ name: 'Gehalt', group_id: inc.id, is_income: true });
  const giro = await api.createAccount({ name: 'DKB Giro', type: 'checking' }, 100000);
  const tages = await api.createAccount({ name: 'Tagesgeld', type: 'savings' }, 500000);
  const depot = await api.createAccount({ name: 'Trade Republic', type: 'investment', offbudget: true }, 250000);
  const alt = await api.createAccount({ name: 'Altes Konto', type: 'checking' }, 0);
  const tx = (date, amount, payee, category, extra = {}) =>
    ({ date, amount, payee_name: payee, imported_payee: payee.toUpperCase(), category: category && cat[category], ...extra });
  await api.importTransactions(giro, [
    tx('2026-10-01', 350600, 'Muster GmbH', 'Gehalt', { notes: 'Gehalt Oktober', imported_id: 'g1' }),
    tx('2026-10-02', -98000, 'Hausverwaltung Klein', 'Miete & Wohnen', { notes: 'Miete' }),
    tx('2026-10-05', -5423, 'REWE Markt', 'Lebensmittel', { notes: 'Kartenzahlung' }),
    tx('2026-10-12', -4210, 'Rewe Sagt Danke (DE12 XXX 3456)', 'Lebensmittel'),
    tx('2026-10-14', -6100, 'Aral', 'Tanken'),
    tx('2026-10-20', -2599, 'Fressnapf', 'Hund'),
    tx('2026-10-21', -1999, 'Unbekannter Laden', null),
    tx('2026-11-02', -98000, 'Hausverwaltung Klein', 'Miete & Wohnen', { notes: 'Miete' }),
    { date: '2026-11-07', amount: -10000, payee_name: 'Kaufhaus', imported_payee: 'KAUFHAUS SAGT DANKE', notes: 'gemischt',
      subtransactions: [
        { amount: -7000, category: cat['Lebensmittel'], notes: 'Essen' },
        { amount: -3000, category: cat['Hund'], notes: 'Futter' }] },
  ]);
  const payees = await api.getPayees();
  const pid = n => { const p = payees.find(p => p.name.toLowerCase() === n.toLowerCase()); if (!p) throw new Error(n + ' fehlt in ' + payees.map(p => p.name)); return p.id; };
  const tr = a => payees.find(p => p.transfer_acct === a).id;
  await api.addTransactions(giro, [
    { date: '2026-10-03', amount: -20000, payee: tr(tages), notes: 'Sparen' },
    { date: '2026-10-04', amount: -15000, payee: tr(depot), notes: 'Sparplan', category: cat['Freizeit'] },
  ], { runTransfers: true });
  // zusammengeführter Empfänger: Regeln und Umsätze zeigen weiter auf die alte ID
  await api.mergePayees(pid('REWE Markt'), [pid('Rewe Sagt Danke (DE12 XXX 3456)')]);
  const rule = (stage, conditionsOp, conditions, actions) => api.createRule({ stage, conditionsOp, conditions, actions });
  await rule('pre', 'and', [{ field: 'imported_payee', op: 'contains', value: 'rewe' }], [{ op: 'set', field: 'payee', value: pid('REWE Markt') }]);
  await rule(null, 'and', [{ field: 'payee', op: 'is', value: pid('REWE Markt') }], [{ op: 'set', field: 'category', value: cat['Lebensmittel'] }]);
  await rule(null, 'or', [{ field: 'notes', op: 'contains', value: 'futter' }, { field: 'payee', op: 'oneOf', value: [pid('Fressnapf')] }], [{ op: 'set', field: 'category', value: cat['Hund'] }]);
  await rule(null, 'and', [{ field: 'imported_payee', op: 'contains', value: 'aral' }, { field: 'amount', op: 'lt', value: -1000 }], [{ op: 'set', field: 'category', value: cat['Tanken'] }, { op: 'append-notes', value: ' #auto' }]);
  await rule('post', 'and', [{ field: 'account', op: 'is', value: giro }, { field: 'amount', op: 'isbetween', value: { num1: -98500, num2: -97500 } }], [{ op: 'set', field: 'category', value: cat['Miete & Wohnen'] }]);
  await rule(null, 'and', [{ field: 'payee', op: 'is', value: pid('Kaufhaus') }], [
    { op: 'set-split-amount', value: 30, options: { method: 'fixed-percent', splitIndex: 1 } },
    { op: 'set', field: 'category', value: cat['Hund'], options: { splitIndex: 1 } },
    { op: 'set-split-amount', value: null, options: { method: 'remainder', splitIndex: 2 } },
    { op: 'set', field: 'category', value: cat['Lebensmittel'], options: { splitIndex: 2 } }]);
  // nicht übertragbar
  await rule(null, 'and', [{ field: 'imported_payee', op: 'contains', value: 'formel' }], [{ op: 'set', field: 'notes', value: '', options: { formula: '=1+1' } }]);
  await rule(null, 'and', [{ field: 'account', op: 'onBudget', value: '' }], [{ op: 'set', field: 'category', value: cat['Freizeit'] }]);
  await send('schedule/create', { schedule: { name: 'Miete' }, conditions: [
    { field: 'payee', op: 'is', value: pid('Hausverwaltung Klein') }, { field: 'account', op: 'is', value: giro },
    { field: 'amount', op: 'isapprox', value: -98000 },
    { field: 'date', op: 'isapprox', value: { start: '2026-12-02', frequency: 'monthly', patterns: [], skipWeekend: false, weekendSolveMode: 'after', endMode: 'never', endOccurrences: 1, endDate: '2026-12-02' } }] });
  await api.deleteCategory(cat['Freizeit'], cat['Tanken']); // Kategorie wird auf eine andere umgeleitet
  await api.closeAccount(alt);
  const res = await send('export-budget');
  if (res.error) throw new Error(JSON.stringify(res));
  fs.writeFileSync(process.argv[2], Buffer.from(res.data));
  for (const [n, a] of Object.entries({ giro, tages, depot })) console.log(n, await api.getAccountBalance(a));
  await api.shutdown();
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
