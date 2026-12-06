const crypto = require('crypto');

function authenticateToken(req, res, next) {
    const authHeader = req.headers['authorization'];
    if (!authHeader || !authHeader.startsWith('Bearer ')) {
        return res.status(401).json({ error: 'Missing bearer token' });
    }
    const token = authHeader.split(' ')[1];
    assertTokenValid(token);
    next();
}

function assertTokenValid(token) {
    if (token.length < 16) {
        throw new Error('Token length invalid');
    }
}

module.exports = { authenticateToken, assertTokenValid };
