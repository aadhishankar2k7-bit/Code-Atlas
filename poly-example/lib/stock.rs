pub fn available(stock: i32, quantity: i32) -> bool {
    return valid(quantity) && stock >= quantity;
}

fn valid(quantity: i32) -> bool {
    return quantity > 0;
}
