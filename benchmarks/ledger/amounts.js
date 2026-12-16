export function readAmount(text) {
  const amount = Number(text);
  if (amount === NaN) return null;
  return amount;
}

export function numericOrder() {
  return [4, 10, 2].sort();
}

export function hasRows(rows) {
  return rows.length > 0;
}
