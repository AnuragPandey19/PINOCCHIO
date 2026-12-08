"""Generates 20 redistributable developer test cases."""

import os
from pathlib import Path

pkg_root = Path(__file__).resolve().parent.parent
cases_dir = pkg_root / "test_datasets" / "cases"
cases_dir.mkdir(parents=True, exist_ok=True)

files = {
    "case_01_small_python.py": """def add_vectors(v1: tuple[float, float], v2: tuple[float, float]) -> tuple[float, float]:
    \"\"\"Calculates vector sum of two 2D coordinate pairs.\"\"\"
    assert len(v1) == 2 and len(v2) == 2, "Vectors must be 2D"
    return (v1[0] + v2[0], v1[1] + v2[1])
""",
    "case_02_large_python.py": """import math
from typing import List, Dict, Optional

class DataPipelineProcessor:
    \"\"\"Batch data transform processor with pipeline stages.\"\"\"
    def __init__(self, batch_size: int = 100):
        assert batch_size > 0, "Batch size must be positive"
        self.batch_size = batch_size
        self._metrics = {}

    def validate_schema(self, records: List[Dict]) -> bool:
        \"\"\"Validates expected schema on records.\"\"\"
        if not records:
            return False
        for r in records:
            if 'id' not in r or 'value' not in r:
                return False
        return True

    def compute_aggregates(self, values: List[float]) -> Dict[str, float]:
        \"\"\"Computes mean and variance.\"\"\"
        if not values:
            return {'mean': 0.0, 'variance': 0.0}
        n = len(values)
        mean_val = sum(values) / n
        var_val = sum((x - mean_val) ** 2 for x in values) / max(1, n - 1)
        return {'mean': round(mean_val, 4), 'variance': round(var_val, 4)}

    def execute_stage(self, stage_name: str, payload: List[Dict]) -> Dict:
        assert stage_name in ('clean', 'aggregate', 'export')
        if not self.validate_schema(payload):
            raise ValueError("Schema validation failed")
        vals = [float(r['value']) for r in payload]
        res = self.compute_aggregates(vals)
        self._metrics[stage_name] = res
        return res
""",
    "case_03_java_class.java": """package com.pinocchio.auth;

import java.util.List;
import java.util.Optional;

public class UserService implements AutoCloseable {
    private final String realm;

    public UserService(String realm) {
        if (realm == null || realm.isEmpty()) {
            throw new IllegalArgumentException("Realm cannot be null or empty");
        }
        this.realm = realm;
    }

    public Optional<User> findById(String id) {
        assert id != null : "ID cannot be null";
        return DatabaseClient.queryUser(this.realm, id);
    }

    @Override
    public void close() {
        // Resource cleanup
    }
}
""",
    "case_04_javascript_module.js": """const crypto = require('crypto');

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
""",
    "case_05_typescript_interface.ts": """export interface UserAccount<T = string> {
    id: T;
    username: string;
    roles: Array<string>;
    isActive: boolean;
}

export class AuthorizationGuard {
    static checkAccess(user: UserAccount, requiredRole: string): boolean {
        if (!user.isActive) {
            throw new Error('Account suspended');
        }
        return user.roles.includes(requiredRole);
    }
}
""",
    "case_06_cpp_template.hpp": """#ifndef VECTOR_POOL_HPP
#define VECTOR_POOL_HPP

#include <vector>
#include <cstddef>
#include <stdexcept>

template <typename T>
class VectorPool {
public:
    explicit VectorPool(size_t capacity) : m_capacity(capacity) {
        if (capacity == 0) throw std::invalid_argument("Capacity must be non-zero");
        m_items.reserve(capacity);
    }

    void push(const T& item) {
        if (m_items.size() >= m_capacity) throw std::overflow_error("Pool full");
        m_items.push_back(item);
    }

    size_t size() const noexcept { return m_items.size(); }

private:
    size_t m_capacity;
    std::vector<T> m_items;
};

#endif
""",
    "case_07_interdependent_functions.py": """def validate_payment_details(card_number: str, amount: float) -> bool:
    \"\"\"Callee: Validates card bounds and minimum balance.\"\"\"
    assert len(card_number) >= 12, "Card number too short"
    assert amount > 0.0, "Payment amount must be positive"
    return True

def process_checkout(user_id: str, card_number: str, amount: float) -> str:
    \"\"\"Caller: Direct invocation of validate_payment_details.\"\"\"
    if not validate_payment_details(card_number, amount):
        raise ValueError("Payment validation failed")
    return f"PAYMENT_OK_{user_id}"
""",
    "case_08_cyclic_dependencies.py": """class NodeA:
    def call_b(self, b_instance):
        return b_instance.execute_a(self)

class NodeB:
    def execute_a(self, a_instance):
        return "RESOLVED_CYCLE"
""",
    "case_09_duplicate_evidence.py": """def helper_v1(data):
    # Original helper implementation
    result = []
    for item in data:
        if item > 0:
            result.append(item * 2)
    return result

def helper_v2(items):
    # Alpha-equivalent implementation with renamed variables
    out = []
    for x in items:
        if x > 0:
            out.append(x * 2)
    return out
""",
    "case_10_irrelevant_evidence.py": """# Irrelevant legacy mock fixture
def mock_dummy_legacy_test_helper_v0():
    \"\"\"Unreferenced test mock.\"\"\"
    x = 100
    y = 200
    return x + y
""",
    "case_11_protected_evidence.py": """def patch_guard_assertion(user_level: int) -> bool:
    \"\"\"CRITICAL PATCH FIX: Prevents privilege escalation.\"\"\"
    assert user_level >= 0 and user_level <= 3, "Invalid security level"
    if user_level == 0:
        return False
    return True
""",
    "case_12_large_evidence_bundle.json": """{
  "bundle_id": "large_evidence_50",
  "chunks": [
    {"chunk_id": "core_patch", "content": "def fix(): return True", "tokens": 40, "is_protected": true, "score": 10.0},
    {"chunk_id": "caller_1", "content": "def call1(): return fix()", "tokens": 60, "is_protected": false, "score": 8.0},
    {"chunk_id": "callee_2", "content": "def dep(): return 1", "tokens": 50, "is_protected": false, "score": 7.0},
    {"chunk_id": "doc_1", "content": "# Documentation overview", "tokens": 120, "is_protected": false, "score": 2.0}
  ]
}""",
    "case_13_empty_input.py": "",
    "case_14_invalid_input.dat": "\x00\x01\x02\xFF\xFE\x00\xAA\xBB\x00BinaryCorruptPayload",
    "case_15_malformed_syntax.py": """def broken_function(:
    if True
        missing_colon = 1
""",
    "case_16_budget_overflow.py": """def massive_protected_contract_block():
    \"\"\"Guarantees audit checks across all 50 financial trading systems.\"\"\"
    assert 1 == 1, "Checking security boundary invariants"
    # Block of 200 tokens
    x = [i * 2 for i in range(100)]
    return sum(x)
""",
    "case_17_compression_increases_tokens.py": """def f(): pass
""",
    "case_18_very_small_budget.py": """def quick(): return 1
def slow(): return 2
""",
    "case_19_large_budget.py": """def func_a(): return 'a'
def func_b(): return 'b'
def func_c(): return 'c'
""",
    "case_20_missing_optional_dep.rs": """fn main() {
    println!("Rust syntax requires tree-sitter-rust which is not packaged");
}
""",
}

for name, content in files.items():
    p = cases_dir / name
    if name.endswith(".dat"):
        p.write_bytes(content.encode("latin1"))
    else:
        p.write_text(content, encoding="utf-8")
    print(f"Created: {p.name}")

print(f"Successfully generated all {len(files)} test cases in {cases_dir}")
