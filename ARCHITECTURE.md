# Architecture

This skill uses a lossless, layered knowledge architecture. Online material may
inform software architecture, but it must not add fortune-telling rules or case
claims to the offline knowledge base.

## Layers

1. `database/cases.json` and `database/cases_mangpai.json` are immutable source
   records. They remain the source of truth and are never replaced by summaries.
2. `database/cases_normalized.json` is a generated retrieval index. Every item
   embeds its complete `raw_record`, so normalization cannot discard a case or
   silently rewrite its source wording.
3. `knowledge/protocol.json` defines shared vocabularies for method, evidence,
   confidence and feedback status. Agent prompts should contain specialist
   workflow only and use this shared contract for common behavior.
4. `scripts/validate_knowledge.py` checks JSON integrity, case preservation,
   schema vocabulary, feedback separation, sensitive data, day-stem coverage,
   and the computable hidden-stem/ten-god relationship.
5. The model retrieves only relevant normalized claims and then cites their
   source case IDs. It may read `raw_record` for context, but feedback must not
   be presented as a prediction made before feedback was known.

`event_years` is best-effort metadata in schema v1 and may be empty. The current
extractor recognizes four-digit Gregorian years; sexagenary and abbreviated
years remain preserved in `raw_record`. Feedback status is also a conservative
heuristic, so ambiguous records use `unresolved` instead of an inferred match.

## Data Flow

```text
immutable source cases
        |
        v
build_case_index.py --> normalized retrieval index
        |                         |
        +--> validate_knowledge.py+
                                  v
chart facts --> method-specific reasoning --> evidence-backed synthesis
```

## Maintenance

After adding or editing a local case, rebuild and validate:

```bash
python3 scripts/build_case_index.py
python3 scripts/validate_knowledge.py
python3 -m unittest discover -s tests -v
```

Case count is an invariant, not a quality score. A single case may yield several
retrieval topics, while its original record remains one preserved case.
