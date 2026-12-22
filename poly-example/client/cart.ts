import { lineTotal } from "./pricing";
import { money } from "./format.js";

export function cartTotal(prices: number[]) {
  let total = 0;
  for (const price of prices) {
    if (price <= 0) {
      continue;
    }
    total += lineTotal(price);
  }
  return money(total);
}

export function summarize(prices: number[]) {
  return cartTotal(prices);
}
