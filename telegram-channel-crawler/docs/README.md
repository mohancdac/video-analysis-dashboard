# `docs/` — the design notes and the handover files

| File | Contents |
|---|---|
| `unified-index.md` | The design note and the producer contract for the `intel` schema. |
| `clean-architecture-roadmap.md` | Remaining boundary debt and the change-driven plan to retire it safely. |
| `projectOverView.txt` | An early note about the purpose of the project. |
| `infrastructure-procurement-spec.pdf` | The hardware specification, for procurement. |
| `crawled_channels.csv` | An export for a handover. |
| `discovered_channels.csv` | An export for a handover. |

## Read `unified-index.md` first

That file explains why `intel` joins on the **selector** and not on the entity.

A Telegram channel, a website and an APK meet through the thing that they share, such as a
UPI ID or a wallet address. They do not meet through a resolution of entities. A person can
join on a shared identifier with confidence. A person cannot join two channels because they
look similar.

The file is also the contract for a producer. Read it before you add a new source to the
index.

## The two CSV files

These are exports for a handover, not live data. They show the shape of a channel list that
this system gives to another team.

The live definition of that shape is in
[`crawler/presentation/streamlit/exports.py`](../crawler/presentation/streamlit/exports.py).
That module owns the columns. These files are older than the two columns for the provenance
of the risk verdict.

## The other documents

The root directory holds two more:

- `CLAUDE.md` — the full guide, with each measurement and each rule.
- `futureArchitectureScaling.md` — **obsolete**. It describes Kafka, Neo4j and MinIO. This is
  not the direction of the project.

| [`web-frontend-plan.md`](web-frontend-plan.md) | Replacing Streamlit: the four gaps, six stages, and what it costs against the targeting work. Written 2026-08-25. |
