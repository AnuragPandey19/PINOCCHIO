function calculateDiscount(price, tier) {
    if (price <= 0) return 0;
    if (tier === 'VIP') {
        return price * 0.2;
    }
    return price * 0.05;
}

module.exports = { calculateDiscount };
