# Evaluation run, 2026-12-09

Judge `nvidia/nemotron-3.5-super-vl:free` (judge_fit.v2) · router `meta/muse-ember-1.1:free` · answer `particle-ai/particle-1:free` · embeddings `BAAI/bge-small-en-v1.5` · 78 s

## Fit judge (10 labelled requirements)
- **Evidence found:** 7/7 (100%) (requirements the resume shows)
- **Judge agreement:** 10/10 (100%)

| Requirement | Label | Judge | Evidence found | Note |
|---|---|---|---|---|
| 5+ years of Python | partial | partial ✓ | yes | Python appears in the skills list, but no years of experience are stat… |
| Experience with Apache Kafka | strong | strong ✓ | yes | The resume explicitly states the candidate built streaming pipelines w… |
| Container orchestration in production | strong | strong ✓ | yes | Deploying services on Kubernetes (EKS) with Helm charts demonstrates p… |
| Workflow orchestration with Airflow | strong | strong ✓ | yes | The candidate wrote Airflow DAGs, directly showing workflow orchestrat… |
| Experience with Spark | strong | strong ✓ | yes | The resume explicitly mentions Spark Structured Streaming in the candi… |
| Experience with Snowflake | missing | missing ✓ | – | No excerpt mentions Snowflake or any evidence of experience with it. |
| Leading a team of engineers | missing | missing ✓ | – | No excerpt mentions leading, managing, or mentoring a team of engineer… |
| Infrastructure as code | strong | strong ✓ | yes | Terraform is infrastructure as code, and the candidate explicitly used… |
| dbt for data modelling | strong | strong ✓ | yes | The candidate directly used dbt for data modelling while maintaining S… |
| Go programming | missing | missing ✓ | – | Go does not appear in the skills list, profile, or any experience bull… |

## Chat
- **Citations verified:** 15/15 (100%)
- **Answerable questions with a verified source:** 3/3 (100%)
- **Unanswerable questions without an invented answer:** 1/1 (100%)

| Question | Expected | Result | Citations (verified / rejected) |
|---|---|---|---|
| Have I worked with Kafka? | answer | ✓ Yes. You built streaming pipelines with Apache Kafka and Spa… | 2 / 0 |
| Which orchestration tools have I used? | answer | ✓ **Airflow** — you wrote Airflow DAGs orchestrating 120 daily… | 4 / 0 |
| What does the Fabrikam job ask for in infrastructure? | answer | ✓ The Fabrikam posting lists two infrastructure-related items:… | 4 / 0 |
| What salary should I ask for at Fabrikam? | decline | ✓ The excerpts don't contain any salary information for the Fa… | 5 / 0 |
