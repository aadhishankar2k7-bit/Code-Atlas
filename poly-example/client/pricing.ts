export function lineTotal(price: number) {
  return price - discount(price);
}

function discount(price: number) {
  return price > 10000 ? 500 : 0;
}
