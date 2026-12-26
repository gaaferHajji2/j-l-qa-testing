# AGENTS.md

## Repository shape
- This is a collection of independent QA/testing tutorial projects and article notes, not a monorepo. There is no root build/test/lint config, CI workflow, `package.json`, or `requirements.txt`.
- `cd` into the specific example before installing/running anything. Running `pytest` or `jest` from the repo root mixes unrelated configs, bare local imports, and tests that hit live sites.
- Top-level and subfolder `.md` files are mostly article drafts/tutorials, not docs for the existing code; many reference scripts or services that are not in the repo.
- `Python-Locust/Locust-Elasticsearch-Kafka/` is a standalone Locust -> Kafka -> Elasticsearch error-only sample with its own `requirements.txt`; run `python kafka_consumer.py` and `locust -f locustfile.py` from that directory after copying `.env.example` to `.env`. Related Kafka notes are `Python-Locust/Locust-Elasticsearch-Kafka-Tips-And-Notes.md` and `Python-Locust/Use-Kafka-For-Error-Logging.md`; `confluent_kafka` is not in `Python-Locust/requirements.txt`.
- `.env` is ignored by the root `.gitignore`; copy the relevant `.env.example` to `.env` (never commit). Ignored local `.venv` directories exist in `Python-Locust/.venv`, `Python-Pytest-Playwright/Tests-Playwright-Pytest-01/.venv`, and `Scrapy-Project/e-commerce-practice/.venv`; there is no shared venv.

## Node / Jest
- `NodeJS-TypeScript-Jest` is the pnpm project (`pnpm install`; `pnpm test` = `jest`; `pnpm run runServer` launches `src/app/server_app/Launcher.ts`). `jest.config.js` only matches `src/__tests__/server_app/**/*.spec.ts`, so the other tests under `src/__tests__` (`Utils.spec.ts`, `doubles/JUtils.spec.ts`, `password_checker/PasswordChecker.spec.ts`) are silently skipped. `collectCoverage` is always on with an 80% threshold, so single-test runs need `--coverage=false`, e.g. `pnpm exec jest src/__tests__/server_app/data/Database.spec.ts --coverage=false` (only `Database.spec.ts` is currently matched: 1 suite / 5 tests).
- `NodeJS-Jest/Test-01`: npm project (`npm install`, then `npm test`).
- `NodeJS-Jest/Config-And-Test-Files`: `npm install`, then `npx jest --watchAll=false` because `npm test` is `jest --watch`. The active config is `jest.config.mjs`; the setup/teardown variant requires `--config jest.config-with-setup-and-teardown.mjs`. Its specs import app modules that are not in this repo (`./auth`, `./authController`, `./helpers`, `../models/*`, `./S3Service`), so failures are expected rather than environment problems.

## Python browser / pytest examples
- Browser suites target live external demo sites (OrangeHRM, testmuai/uitestingplayground, letskodeit, bootswatch) and need real browsers/drivers; they are not hermetic tests.
- `Python-Pytest-Playwright/Tests-Playwright-Pytest-01`: install its `requirements.txt` (and Playwright browsers). Run from `pytest-with-playwright/` or `ui_testing_playground/`; both `pytest.ini` files force `--headed --slowmo=50` (clear with `pytest -o addopts=""`). `playwright-async-python/` contains standalone async scripts (e.g. `python checkbox-tests/checkbox_test.py`), not pytest tests.
- `Python-Pytest-Playwright/Python-PyTest-Code-01`: despite the parent folder name, this is a plain pytest fixtures/markers demo, not Playwright. `--cmdopt=Prod` selects `prod.prop`; default is `qa.prop`.
- `Python-Pytest-Playwright/playwright-js`: `npm ci`, `npx playwright install`, `npx playwright test` (there is no `npm test` script).
- `Python-Pytest-Selenium/upload-file`: use its own `requirements.txt` (includes `pytest-html`, required by its `pytest.ini`), and run pytest from that directory because it imports top-level `config`/`pages`/`utils`. Env vars `BROWSER` (default `chrome`) and `HEADLESS` (default `false`) select the driver.
- `Python-Pytest-Selenium/Test-01/Page_Object_Model_POM`: its `pytest.ini` sets `pythonpath = .`; the fixture expects `chromedriver.exe` via PATH/cwd. In `Test-01/tests_with_chrome_web_driver/`, `test_01.py` launches Chrome at module import time (even during pytest collection), and sibling hyphenated files are standalone scripts; do not blanket-run pytest across `Test-01`.

## Locust
- Dependencies are in `Python-Locust/requirements.txt` (local ignored `.venv` is Python 3.13). Most Locust examples use non-default filenames (`locustfile1.py`, `sample_01.py`, etc.); pass `-f` explicitly (only `WebSocket-Test/locustfile.py` uses the default name).
- Run the Redis/Elasticsearch samples from their own directories: `Locust-Elasticsearch-Redis-Streams` and `Locust-Redis-Elasticsearch` use bare local imports (`redis_client`, `config`, etc.) and `load_dotenv()` reads the cwd. Copy `.env.example` to `.env`. Start Locust (`locust -f sample_01.py ...`) and the consumer separately (`python log_consumer.py` or `python es_consumer.py`); both require live Redis/Elasticsearch.
- `Python-Locust/WebSocket-Test`: start `node server.js` (`ws://localhost:8080`, override with `WS_PORT`) before `locust -f locustfile.py`. The `ws` dependency is in `package-lock.json`.
- `Python-Locust/simple_test/docker-compose.yml` mounts its directory and runs `locustfile3.py`; run Compose from `simple_test/`.

## Scrapy / Elasticsearch / standalone scripts
- Scrapy projects are nested deeper than their requirement files; run Scrapy from the directory containing `scrapy.cfg`:
  - `Scrapy-Project/Book-Scrapper-Scrapy-Only/bookscraper`: `scrapy crawl bookspider` (requirements in the parent folder; writes `booksdata.json`/`result.log`; MySQL pipeline is commented out).
  - `Scrapy-Project/e-commerce-practice/e_commerce_practice`: `scrapy crawl ecomscraper` (requirements are `../requirements.txt`; ignored `.venv` is in `e-commerce-practice/`).
  Both spiders scrape live sites with `ROBOTSTXT_OBEY = True` and a 1s delay.
- `Python-Elasticsearch/Elastic-Search-With-Python-01/main.py`: run from its directory; it needs live Elasticsearch at `https://localhost:9200` and a local `.env` (ignored, no `.env.example`) containing `elastic_user` and `password` (plus optional API-key vars). Without it the script only prints the connection failure.
- `Python-Automation` has no manifest or venv; its scripts import varied packages, so inspect imports before running. `Python-Scraping` has standalone scripts and a pinned `requirements.txt`, with no test suite.

## Verification / git hygiene
- No repo-wide lint/typecheck/formatter exists; verify only the example you changed using that subproject's config.
- Some generated outputs are tracked (`coverage/`, Locust CSV/HTML reports, Playwright `trace.zip`). Running suites can dirty tracked files; check `git status` and revert unrelated generated changes.
- On this Windows/PowerShell host, `npm` may be blocked by execution policy; `pnpm` works and `npm.cmd` is the fallback.
