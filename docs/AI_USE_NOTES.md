# AI use notes

Information for the paper's declaration on the use of generative AI.

## What was produced with AI assistance

The platform (backend, frontend, tests, scripts and the documentation in `docs/`) was implemented by an AI coding
assistant (Claude Code with Claude Opus 5.5) working from a written specification prepared by the authors
(`CLAUDE_CODE_PROMPT.md`, not part of the artifact). This includes:

- the process simulator, ICS layer, network model, digital twin and integrity monitor;
- the agent loop, provider adapters and the scripted mock provider;
- the attack scenarios, injection templates and plant content (synthetic data) as drafted from the specification;
- the implementations of the literature baselines B1 to B11, after reading their papers and, where available,
  their official code (AgentDojo, Progent, MELON, CaMeL, FIDES; see `BASELINES.md`);
- the experiment engine, statistics, figures, LaTeX tables and exports;
- the GUI;
- the test suite and this documentation.

## What the AI did not decide

- The research questions, hypotheses, design of the study, scenarios, defences and statistical methods were set
  by the authors in the specification.
- Deviations from the specification are listed in `DEVIATIONS.md`; each is a technical necessity or a choice
  where the specification was silent, recorded for the authors' review.
- The injection templates must be approved by the authors in the GUI before confirmatory use.
- Results are produced by running the platform; the interpretation is the authors' responsibility.

## LLMs as experimental subjects

The agents under study are LLMs (Claude through the user's own Claude Code CLI, Gemini through the user's API
key). Their outputs are data of the study, recorded verbatim with the reported model identifiers. During
development, real LLM calls were limited and logged (`LLM_INTEGRATION_FINDINGS.md`, call log); all other
development runs used the scripted mock provider, whose data are marked `test_only` or `demo` and excluded from
results.

## Verification

Every component is covered by automated tests (`VALIDATION_REPORT.md`). Baseline implementations were checked
against their sources; where only an abstract was available (B8) or the original relies on unavailable
components (B9 embedding model, B10 interpreter, B11 library), the fidelity label says so.
