"""Demonstration of multi-language AST parsing across languages."""

from token_optimizer import TokenOptimizer

def demo():
    optimizer = TokenOptimizer()
    
    samples = {
        "python": ("def solve(n: int) -> int:\n    return n * 2\n", "calc.py"),
        "javascript": ("function formatUser(u) {\n    return u.name.toUpperCase();\n}\n", "user.js"),
        "java": ("public class App {\n    public static void main(String[] args) {\n        System.out.println(1);\n    }\n}\n", "App.java"),
    }
    
    for lang, (code, filename) in samples.items():
        res = optimizer.parse_file(code, filename)
        print(f"Language: {res.language}")
        print(f"Confidence: {res.parse_confidence}")
        print(f"Symbols found: {[s.name for s in res.symbols]}")
        print("-" * 40)

if __name__ == "__main__":
    demo()
