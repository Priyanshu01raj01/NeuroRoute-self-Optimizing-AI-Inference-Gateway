"""Synthetic workload generator. Prompts are generated from templates so they flow through the
real analyzer → router → adapter pipeline exactly like user traffic."""
from __future__ import annotations

import random
from dataclasses import dataclass

from app.core.schemas import InferenceRequest, RoutingMode

WORKLOAD_CLASSES = [
    "simple", "coding", "reasoning", "creative", "summarization", "long_context", "low_latency", "low_cost", "high_quality",
]

DEFAULT_MIX = {
    "simple": 0.18, "coding": 0.16, "reasoning": 0.12, "creative": 0.08, "summarization": 0.12,
    "long_context": 0.04, "low_latency": 0.10, "low_cost": 0.10, "high_quality": 0.10,
}

_TERMS = ["HTTP", "DNS", "a mutex", "TCP", "an API", "a hash table", "OAuth", "a CDN", "Kubernetes", "a JWT", "latency",
          "a vector database", "gradient descent", "a load balancer", "TLS", "REST", "GraphQL", "a cache"]
_CODE_TASKS = ["detects duplicate values in a list", "parses a CSV file and returns the column averages",
               "reverses a linked list", "validates an email address with a regex", "merges two sorted arrays",
               "implements an LRU cache", "computes the nth Fibonacci number iteratively", "flattens a nested dictionary"]
_LANGS = ["Python", "JavaScript", "TypeScript", "Go", "Rust", "Java"]
_REASONING = ["Analyze the trade-offs between consistency and availability in a distributed database, step by step.",
              "Prove that the square root of 2 is irrational, with a rigorous proof.",
              "Solve this logic puzzle step by step: three boxes are mislabeled; how many draws identify all of them?",
              "Analyze a complex algorithmic problem: find the minimum cost to connect all cities under budget constraints.",
              "Evaluate the trade-offs of three caching strategies and derive which minimizes tail latency.",
              "Reason step by step about why the greedy algorithm fails for the 0/1 knapsack problem."]
_CREATIVE = ["Write a poem about {t} at midnight.", "Write a short story about a robot who learns {t}.",
             "Write a catchy slogan for a startup that sells {t}.", "Write song lyrics about {t}."]
_TOPICS = ["autumn", "the ocean", "friendship", "coffee", "the city", "time", "a lighthouse", "electric cars"]
_SENTENCES = ["The quarterly report shows steady revenue growth across all regions.",
              "Customer churn decreased after the onboarding flow was redesigned.",
              "Infrastructure costs rose due to increased GPU utilization during peak hours.",
              "The team shipped three major features and resolved most outstanding incidents.",
              "Market conditions remain uncertain, but demand for automation tools is strong.",
              "Latency improvements came primarily from caching and connection pooling."]
_LANGS_T = ["French", "Spanish", "German", "Hindi", "Japanese"]
_CLASSIFY = ["Classify the sentiment of this review: '{s}'", "Categorize this support ticket: '{s}'",
             "Classify this email as spam or not: '{s}'"]


@dataclass
class Workload:
    workload_class: str
    request: InferenceRequest


class WorkloadGenerator:
    def __init__(self, seed: int | None = None, mix: dict[str, float] | None = None):
        self.rng = random.Random(seed)
        mix = {k: v for k, v in (mix or DEFAULT_MIX).items() if k in WORKLOAD_CLASSES and v > 0}
        if not mix:
            mix = DEFAULT_MIX
        self.classes = list(mix)
        self.weights = [mix[c] for c in self.classes]

    def _paragraph(self, n: int) -> str:
        return " ".join(self.rng.choice(_SENTENCES) for _ in range(n))

    def make(self, cls: str) -> InferenceRequest:
        r = self.rng
        if cls == "simple":
            return InferenceRequest(prompt=r.choice(["What is {t}?", "Define {t}.", "What does {t} do?"]).format(t=r.choice(_TERMS)))
        if cls == "coding":
            if r.random() < 0.35:
                p = (f"Refactor this {r.choice(_LANGS)} code to be thread-safe and production ready, handle edge cases "
                     f"and add unit tests:\n```\nclass Cache:\n    def get(self, k):\n        return self.d[k]\n```")
            else:
                p = f"Write a {r.choice(_LANGS)} function that {r.choice(_CODE_TASKS)}."
            return InferenceRequest(prompt=p)
        if cls == "reasoning":
            return InferenceRequest(prompt=r.choice(_REASONING))
        if cls == "creative":
            return InferenceRequest(prompt=r.choice(_CREATIVE).format(t=r.choice(_TOPICS)))
        if cls == "summarization":
            return InferenceRequest(prompt=f"Summarize the following text in three bullet points: {self._paragraph(r.randint(6, 30))}")
        if cls == "long_context":
            return InferenceRequest(prompt=f"Here is a long internal document. {self._paragraph(r.randint(380, 520))} "
                                           "Extract the main themes and list open risks.")
        if cls == "low_latency":
            return InferenceRequest(prompt=f"Quickly: what is {r.choice(_TERMS)}?", max_latency_ms=r.choice([400, 600, 800]))
        if cls == "low_cost":
            if r.random() < 0.5:
                p = r.choice(_CLASSIFY).format(s=r.choice(_SENTENCES))
            else:
                p = f"Translate into {r.choice(_LANGS_T)}: '{r.choice(_SENTENCES)}'"
            return InferenceRequest(prompt=p, mode=RoutingMode.LOW_COST, max_cost=0.0008)
        if cls == "high_quality":
            p = r.choice([
                f"Compute the correlation, trend and statistics in this dataset of monthly sales and forecast next quarter: {self._paragraph(4)}",
                f"Write a production {r.choice(_LANGS)} function that {r.choice(_CODE_TASKS)}, accurate and well tested.",
                r.choice(_REASONING),
            ])
            return InferenceRequest(prompt=p, mode=RoutingMode.HIGH_QUALITY)
        raise ValueError(f"unknown workload class {cls}")

    def next(self) -> Workload:
        cls = self.rng.choices(self.classes, weights=self.weights, k=1)[0]
        return Workload(cls, self.make(cls))

    def generate(self, n: int) -> list[Workload]:
        return [self.next() for _ in range(n)]
