// A made-up spreadsheet to try the import with. The dates move with today, or it would go stale.

const uk = (from: Date, plusDays: number) =>
  new Date(from.getFullYear(), from.getMonth(), from.getDate() + plusDays).toLocaleDateString("en-GB");

/** Named like a real export, not like our screens. One row is wrong on purpose. */
export function exampleOrders(today = new Date()): string {
  const d = (n: number) => uk(today, n);
  const late = [`PO-88120,Aster Pumps Ltd,${d(1)}`, `PO-88131,Fenwick Seals,${d(2)}`];
  return [
    "Sales Order No,Order Date,Cust Name,Customer Type,Item Description,Qty Ordered,Net Value,Due Date,Depot,PO Number,Vendor,ETA",
    `48210,${d(-6)},Larkhill Water Services,Key,Pump 40mm,12,"2,340.00",${d(4)},Hull,${late[0]}`,
    `48214,${d(-5)},Brindle Farms,Trade,Pump 40mm,6,"1,170.00",${d(4)},Hull,${late[0]}`,
    `48219,${d(-5)},Osprey Marine,Key,Pump 40mm,20,"3,900.00",${d(5)},Hull,${late[0]}`,
    `48222,${d(-4)},Tarn Hotels,Trade,Pump 40mm,4,780.00,${d(5)},Hull,${late[0]}`,
    `48225,${d(-4)},Brindle Farms,Trade,Shaft seal 25mm,30,345.00,${d(6)},York,${late[1]}`,
    `48226,${d(-3)},Osprey Marine,Key,Shaft seal 25mm,50,575.00,${d(6)},York,${late[1]}`,
    `48231,${d(-3)},Tarn Hotels,Trade,Valve 15mm,ten,95.00,${d(7)},York,,,`,
    `48233,${d(-2)},Larkhill Water Services,Key,Valve 15mm,40,380.00,${d(7)},Hull,,,`,
  ].join("\r\n");
}

export const exampleStock = () =>
  ["Item Description,Depot,Free Stock", "Pump 40mm,York,26", "Shaft seal 25mm,Hull,35"].join("\r\n");

export function download(name: string, text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", text], { type: "text/csv" }));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
