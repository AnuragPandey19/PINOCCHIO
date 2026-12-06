"""Demonstration of recovery ladder when protected evidence exceeds tight budget."""

from token_optimizer import TokenOptimizer, ScoredChunk

def demo():
    optimizer = TokenOptimizer()
    
    # Protected chunk is 300 tokens, but budget is only 200 tokens
    chunks = [
        ScoredChunk("p1", "def protected_core():\n    return 42\n" + "# comment\n" * 40, 300, "patch", is_protected=True, score=10.0),
        ScoredChunk("a1", "def aux(): pass", 50, "aux", is_protected=False, score=1.0),
    ]
    
    print("Testing recovery mechanism with tight 200 token budget...")
    selected, tokens, score = optimizer.optimize_chunks(chunks, token_budget=200, use_compression=True)
    print(f"Result count: {len(selected)}, Retained tokens: {tokens}, Total score: {score}")

if __name__ == "__main__":
    demo()
