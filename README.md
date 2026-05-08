# 🛡️ Verifi Security Console (FraudGuardian)

Verifi is an enterprise-grade, **AI-driven fraud detection and surveillance platform**. It orchestrates a suite of advanced Machine Learning models—from ensemble classifiers to unsupervised anomaly detectors—to monitor transactions, analyze customer behavior, mitigate insider threats, and scrutinize decentralized finance (DeFi) interactions.

At the core of Verifi is a **Multi-Tool Agentic AI Investigation Engine** that autonomously queries the platform's ML modules to synthesize step-by-step reasoning chains and generate comprehensive risk reports.

---

## 🏗️ System Architecture

The platform is designed as a decoupled, high-performance architecture:

- **Frontend (React + Vite + TailwindCSS + Framer Motion):**
  A dark-themed, glassmorphism-styled security dashboard. It features live WebSocket feeds, dynamic ML model observatories, and animated reasoning chains for the AI Agent.
- **Backend (FastAPI):**
  A high-throughput API gateway that routes requests, maintains WebSocket connections for live DeFi radar feeds, and serves the ML inference engines.
- **Hierarchical LangGraph Orchestrator:**
  A stateful, multi-agent pipeline replacing the old single-agent design. It utilizes specialized nodes (Triage, Fiat Investigator, Crypto Investigator, RAG, and Synthesizer) coupled with NLI anti-hallucination guardrails to conduct complex fraud investigations.

```mermaid
graph TD
    A[React/Vite Frontend] <-->|REST API / WebSockets| B[FastAPI Backend]
    B --> C(ML 1: Ensemble Scorer)
    B --> D(ML 2: GMM Anomaly)
    B --> E(ML 3: IsolationForest)
    B --> F(ML 4: Graph Centrality)
    B --> TG(ML 5: Temporal Graph)
    B --> FS[(Feature Store Cache)]
    B --> RLHF[POST /api/ml/feedback]
    RLHF --> JSON[(data/rlhf_logs.json)]
    
    B <--> G{LangGraph Orchestrator}
    
    subgraph LangGraph Pipeline
        G_T[Triage Node] -->|Fiat| G_F[Fiat Investigator]
        G_T -->|Crypto| G_C[Crypto Investigator]
        G_T -->|Both| G_F
        G_F -.->|Both Route| G_C
        G_F --> G_R[Hybrid RAG]
        G_C --> G_R
        G_R --> G_S[CRO Synthesizer + ToT]
    end

    subgraph Zero-Hallucination Gauntlet
        G_S --> G_NLI[NLI Verifier]
        G_NLI --> G_DA[Devils Advocate]
        G_DA --> G_BE[Blind Extractor]
        G_BE --> G_J{Supreme Court Judge}
        G_J -->|REJECTED| G_S
        G_J -->|APPROVED| G_FMT[Formatting Node]
    end
    
    G_S <-->|LLM Inference| H[Gemini 2.0 Flash]
    G -.-> G_T
```

---

## 🧠 Machine Learning Pipeline

Verifi employs a multi-layered, specialized ML architecture. Each risk domain is handled by a dedicated engine with its own preprocessing, modeling technique, and Explainable AI (XAI) methodology.

### 1. Transaction Fraud Detector (Ensemble Model)
* **Type:** Soft-Voting Classifier Ensemble (`RandomForest` + `GradientBoosting` + `LogisticRegression`)
* **Preprocessing:** SMOTE (Synthetic Minority Over-sampling Technique) for handling extreme class imbalance.
* **Explainability (XAI):** Uses **SHAP (SHapley Additive exPlanations)** to extract top contributing features for flagged transactions.

### 2. Customer Behavior & Employee Threat
* **Type:** Unsupervised `GaussianMixture` & `RandomForestRegressor`
* **Mechanics:** Analyzes internal telemetry (failed logins, overrides) and session data (velocity, device changes) to assign a continuous risk score and log-likelihood anomaly rating.

### 3. Crypto / DeFi Threat Assessment
* **Type:** Unsupervised `IsolationForest` (150 estimators, 5% contamination)
* **Mechanics:** Trains on synthetic Ethereum mainnet activity to flag outlier transactions operating on the fringe of the feature space (Gas usage, Gwei price, Tx Value).

### 4. Transaction Graph Analytics
* **Type:** NetworkX Graph Machine Learning
* **Mechanics:** Builds a directed graph of wallets, users, and exchanges. Computes **PageRank**, Eigenvector, and Betweenness Centrality (weighted by transaction volume) to identify potential money laundering hubs via 2-sigma anomaly detection.

### 5. 2-Stage Hybrid Threat Intel RAG
* **Type:** Parallel Sparse/Dense Retrieval + Cross-Encoder Reranking
* **Mechanics:** 
  1. **Retrieval**: Queries incoming risk profiles against historical attack vectors simultaneously using BM25 (sparse keyword) and `sentence-transformers` (dense cosine similarity).
  2. **Fusion**: Merges both retriever outputs using Reciprocal Rank Fusion (RRF).
  3. **Reranking**: Scores the fused list via a Cross-Encoder (`ms-marco-MiniLM-L-6-v2`) to surface the most relevant MITRE ATT&CK TTPs.

### 6. Anti-Hallucination NLI Verification
* **Type:** Natural Language Inference (Cross-Encoder)
* **Mechanics:** Before the final Suspicious Activity Report (SAR) is served, the system runs a DeBERTa NLI cross-encoder model to verify that the LLM's claims strictly **entail** the raw database evidence. If a contradiction is detected (score > 0.5), the report is flagged for hallucinations.

### 7. Conformal Prediction Calibrator
* **Type:** Uncertainty Estimation
* **Mechanics:** Wraps point risk scores (e.g., 72) and model uncertainty metrics to output a calibrated Confidence Interval (e.g., `[69, 75]`). If the ML model's uncertainty spread exceeds 15 points, the prediction is flagged as `requires_human_review`.

### 8. Deterministic Citation Guardrail
* **Type:** Regex Verification
* **Mechanics:** Enforces a strict "No Evidence, No Talk" policy. It scans the LLM output for `[Source: ID]` tags and cross-references them against a whitelist of valid DB evidence IDs. Any hallucinated sources instantly flag the output.

### 9. RLHF Feedback Loop
* **Type:** Human-in-the-Loop Logging
* **Mechanics:** A dedicated API endpoint (`POST /api/ml/feedback`) captures human analyst verdicts (Fraud/Not Fraud) on flagged transactions. These corrections are written to a structured JSON log, enabling future model retraining and fine-tuning via `partial_fit`.

### 10. GraphRAG Knowledge Graph Engine
* **Type:** Entity-Relationship Extraction + In-Memory Knowledge Graph
* **Mechanics:** Uses LLM-based (Gemini) or heuristic triplet extraction to build a NetworkX directed knowledge graph from raw investigation evidence (e.g., `Wallet_A -> TRANSFERRED_TO -> MIXER_001`). The synthesizer queries this graph via strict adjacency lookups to ground its reports in actual graph edges, preventing relationship hallucinations.

### 11. Tree-of-Thoughts (MCTS) Multi-Path Reasoning
* **Type:** Monte Carlo Tree Search-inspired hypothesis generation
* **Mechanics:** Instead of a single SAR draft, the synthesizer generates **3 distinct reasoning paths**. Each path is scored on: (1) GraphRAG alignment — does the hypothesis reference real KG entities? (2) NLI Entailment — does it contradict the evidence? The highest-scoring, fully verified path is selected as the final verdict.

### 12. Temporal Graph Neural Analytics
* **Type:** Time-Windowed Velocity Spike Detection
* **Mechanics:** Extends the static PageRank graph with transaction timestamps. Uses sliding time windows to compare recent transaction velocity against a 7-day baseline average. Nodes exceeding **3x the baseline hourly rate** are flagged as temporal anomalies, detecting sudden laundering bursts in real-time.

### 13. Real-Time Feature Store Cache
* **Type:** Redis / In-Memory Dictionary Cache
* **Mechanics:** Pre-computes ML features (risk scores, anomaly signals, graph centrality) and caches them with configurable TTL. Achieves **<50ms latency** for repeated queries. Gracefully falls back to an in-memory Python dictionary when Redis is unavailable.

---

## 🤖 LangGraph Zero-Hallucination Gauntlet

Verifi replaces manual SOC workflows with a recursive, multi-agent AI swarm powered by **LangGraph**.

When a suspicious scenario is detected, the Orchestrator engages:
1. **Triage Node:** Analyzes initial ML signals and routes to Fiat/Crypto/Both arms.
2. **Parallel Investigators:** Collect SQL and Web3 evidence autonomously.
3. **Hybrid RAG:** 2-Stage retrieval (BM25 + Dense + RRF + Reranking) against MITRE ATT&CK TTPs.
4. **GraphRAG + Tree-of-Thoughts Synthesizer:** Builds a knowledge graph from evidence, generates 3 reasoning paths, scores them on KG alignment + NLI entailment, selects the best.
5. **NLI Verifier:** Cross-checks the SAR against raw evidence using DeBERTa.
6. **Devil's Advocate:** A ruthless defense attorney agent that cross-examines the verdict for logic gaps.
7. **Blind Claim Extractor:** Extracts atomic claims from the verdict (blind to evidence) and verifies each against the data.
8. **Supreme Court Judge:** Final ruling: APPROVED or REJECTED. If REJECTED, the graph **recursively loops** back to the Synthesizer (max 2 retries) with the Judge's feedback.
9. **Formatting Node:** Ensures the final output strictly matches the expected JSON schema for the React UI.

```mermaid
sequenceDiagram
    participant User
    participant Graph as LangGraph Orchestrator
    participant Nodes as Agent Nodes
    participant Gemini as Gemini 2.0 (CRO)
    participant Gauntlet as Zero-Hallucination Gauntlet
    
    User->>Graph: POST /api/langgraph/investigate
    Graph->>Nodes: Triage + Evidence Collection
    Nodes->>Nodes: Hybrid RAG + GraphRAG KG
    Graph->>Gemini: Tree-of-Thoughts (3 paths)
    Gemini-->>Graph: Best path selected
    Graph->>Gauntlet: NLI Verification
    Gauntlet->>Gauntlet: Devils Advocate Cross-Exam
    Gauntlet->>Gauntlet: Blind Claim Extraction
    Gauntlet->>Gauntlet: Supreme Court Judge
    alt REJECTED (max 2x)
        Gauntlet-->>Graph: Feedback to Synthesizer
        Graph->>Gemini: Rewrite with feedback
    end
    Gauntlet->>Graph: APPROVED
    Graph-->>User: Verified SAR Report
```

*(The system features robust graceful fallbacks. If LangGraph, LLM APIs, or heavy ML models fail to load, it degrades to deterministic, rule-based execution to ensure zero downtime).*

---

## 📊 ML Model Observatory

A dedicated dashboard for ML Ops and Security Engineers to monitor model health in real-time.
- **Model Metadata:** View training sample counts, anomaly thresholds, and operational status.
- **Feature Importance:** Animated feature-importance bars display the live impact distribution of features across the models.
- **Graceful Fallbacks:** The dashboard visually indicates if a model is running "active" inference or using synthetic "fallback" generation due to missing artifacts.

---

## 🚀 Getting Started

### Prerequisites
- Python 3.9+
- Node.js 18+

### 1. Backend Setup
```bash
# Install Python dependencies
pip install -r requirements.txt

# Set Environment Variables (Optional but recommended)
export GOOGLE_API_KEY="your_gemini_key"
export ALCHEMY_URL="your_alchemy_https_url"
export ALCHEMY_WSS_URL="your_alchemy_wss_url"
export ETHERSCAN_API_KEY="your_etherscan_key"

# Run the FastAPI server
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

### 2. Frontend Setup
```bash
cd Frontend
npm install

# Run the React/Vite development server
npm run dev
```
Navigate to `http://localhost:5173` to access the Verifi Security Console.

---
*Built for the future of enterprise security.* 🛡️