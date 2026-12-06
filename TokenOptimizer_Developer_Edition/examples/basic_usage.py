"""Example demonstrating basic standalone token optimization."""

from token_optimizer import TokenOptimizer, ScoredChunk

def main():
    optimizer = TokenOptimizer(default_budget=500)
    
    chunks = [
        ScoredChunk(
            chunk_id="chunk_core_patch",
            content="def calculate_total(items):\n    return sum(item.price for item in items)",
            tokens=80,
            category="patch_hunk",
            is_protected=True,
            score=10.0,
        ),
        ScoredChunk(
            chunk_id="chunk_primary_caller",
            content="def checkout(cart):\n    total = calculate_total(cart.items)\n    return process_payment(total)",
            tokens=120,
            category="caller",
            is_protected=False,
            score=8.5,
        ),
        ScoredChunk(
            chunk_id="chunk_logging_util",
            content="def log_event(name, payload):\n    logger.info(f'{name}: {payload}')",
            tokens=150,
            category="utility",
            is_protected=False,
            score=2.0,
        ),
    ]
    
    selected, total_tokens, total_score = optimizer.optimize_chunks(
        chunks=chunks,
        token_budget=250,
    )
    
    print(f"Retained chunks: {len(selected)}")
    print(f"Total tokens used: {total_tokens} (budget: 250)")
    print(f"Total score: {total_score:.2f}")
    for c in selected:
        print(f" - [{c.chunk_id}] protected={c.is_protected} tokens={c.tokens} score={c.score}")

if __name__ == "__main__":
    main()
