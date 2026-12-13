# Engineering citations

The **engineering-guidelines** campaign harness requires every procured part
to carry a published source before the campaign can pass.

## Citation kinds

| Kind | Locator | Hash |
|------|---------|------|
| `standard` | PartSpec / catalogue standard text | not required |
| `datasheet` / `manufacturer_page` | `https://…` URL | required for `status=manufacturer` |
| `journal_article` | DOI (`10.xxxx/…`) or URL | **always** required (`content_sha256` of retrieved snapshot) |
| `handbook` | handbook section locator | required for `status=manufacturer` |

Never invent DOIs or datasheet URLs. Missing stays missing.

## Campaign

```text
run_design_campaign(goal_id="engineering_cited_design")
```

Stages: seed from grounded catalogue → citation gate → verify → persist.
If blocked, `attach_part_citation` then `resume_design_campaign`.

## Related

- [Campaigns](campaign.md)
- [Adapters](adapters.md)
- [Invariants](invariants.md)
