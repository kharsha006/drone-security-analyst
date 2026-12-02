# AI-assisted development log

## Tool used
Claude (Anthropic), in a single chat session, with a sandboxed Linux environment (Python 3.12, no network access, 1 vCPU) for running code.

## What it generated
Essentially all source code, tests and documentation in this repository, in 9 phases following the project brief: configuration, video reader/frame extractor, telemetry simulator, YOLO and BLIP wrappers, SQLAlchemy models/repositories/indexer, event processor, alert engine, agent (tools, context manager, summaries, router, LLM adapter), pipeline service, SQL store, FastAPI app, Streamlit dashboard, requirements, benchmark script, and these documents.

## Validation actually performed
- Executed the Python unit tests in the sandbox (42 passed, 13 skipped for missing dependencies at the time of writing; see `testing.md`).
- Syntax-checked (`py_compile`) all modules, including those that could not be executed (SQLAlchemy layer, API, dashboard).
- Ran the benchmark in mock mode and recorded its output.

## Debugging performed
- Two failing agent tests (initial run) were caused by wrong expectations: the seeded scenario legitimately triggers the repeated-vehicle alert from the alert engine. The tests were corrected; the code was not changed.
- A one-line replacement missed its target (summary assertion) and was fixed on the next run.
- Test output contained expected error logs from deliberately injected failures (corrupt video, simulated OOM).

## What was NOT done by the AI session
Real YOLO/BLIP inference, SQLAlchemy/FastAPI/Streamlit execution, LangChain adapter execution, installation of the dependency list, and ruff linting were not performed (no network). The CLIP extension was not built.

## Manual changes and review by the developer
**[Fill in honestly before submission]**: list what you changed or reviewed yourself, which tests you ran on your machine, any bugs you found and fixed, and what you can explain in an interview. Do not claim work that you did not do.
