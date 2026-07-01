from signals import score_llm_signal, score_stylometric_signal
from scoring import compute_confidence
import json

inputs = [
    (
        "CLEARLY AI",
        "Artificial intelligence represents a transformative paradigm shift in modern society. It is important to note that while the benefits of AI are numerous, it is equally essential to consider the ethical implications. Furthermore, stakeholders across various sectors must collaborate to ensure responsible deployment.",
    ),
    (
        "CLEARLY HUMAN",
        "ok so i finally tried that new ramen place downtown and honestly? underwhelming. the broth was fine but they put WAY too much sodium in it and i was thirsty for like three hours after. my friend got the spicy version and said it was better. probably won't go back unless someone drags me there",
    ),
    (
        "BORDERLINE FORMAL HUMAN",
        "The relationship between monetary policy and asset price inflation has been extensively studied in the literature. Central banks face a fundamental tension between their mandate for price stability and the unintended consequences of prolonged low interest rates on equity and real estate valuations.",
    ),
    (
        "BORDERLINE LIGHTLY EDITED AI",
        "I've been thinking a lot about remote work lately. There are genuine tradeoffs — flexibility and no commute on one side, isolation and blurred work-life boundaries on the other. Studies show productivity varies widely by individual and role type.",
    ),
]

for label, text in inputs:
    print(f"--- {label} ---")
    llm = score_llm_signal(text)
    stylo = score_stylometric_signal(text)
    result = compute_confidence(llm, stylo)
    print(f"LLM score:          {llm.get('ai_probability')}")
    print(f"Stylometric score:  {stylo.get('stylometric_ai_probability'):.4f}")
    print(f"Combined confidence:{result['confidence']}")
    print(f"Attribution:        {result['attribution']}")
    print()
