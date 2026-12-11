# Config-driven category question forms

Any category can now get a multi-question form defined entirely in
`config.yaml` — no code, no rebuild, no new Pydantic field or JSX per
question. This is additive: Network, Hardware, and Social Media keep their
existing hardcoded fields exactly as they are. This mechanism is for any
*other* category, including brand-new ones.

---

## Add a category's questions

```yaml
category_forms:
  Vendor Request:
    - id: vendor_name
      type: text
      label_en: "Vendor name"
      label_he: "שם הספק"
      required: true

    - id: urgency
      type: select
      label_en: "How urgent is this?"
      label_he: "מה רמת הדחיפות?"
      options: [Low, Medium, High]
      required: true

    - id: needs_po
      type: checkbox
      label_en: "A purchase order already exists"
      label_he: "כבר קיימת הזמנת רכש"

    - id: po_number
      type: text
      label_en: "PO number"
      label_he: "מספר הזמנת רכש"
      show_if: { field: needs_po, equals: true }
      required: true

    - id: notes
      type: textarea
      label_en: "Additional details"
      label_he: "פרטים נוספים"
```

The top-level key (`Vendor Request` above) must match a real category name —
add it to `tickets.categories` or a team's `team_categories` list the same
way you already did for Social Media, or it will never be selectable and the
form will never appear.

## Field reference

| Key | Required | Notes |
|---|---|---|
| `id` | yes | The key the answer is stored under. Change this later and old tickets keep their old answer under the old id — treat it as permanent once tickets exist. |
| `type` | yes | `text`, `textarea`, `select`, `multiselect`, or `checkbox`. |
| `label_en` / `label_he` | yes | Literal text, shown as typed — not a translation key. This is why the form lives in YAML: change the wording here and it's live on next restart, no rebuild. |
| `required` | no | Ignored for `checkbox` — an unchecked box is a complete answer, not a missing one, so there's nothing to enforce. |
| `options` | select only | Inline list, specific to this one question. |
| `options_from` | select / multiselect | Use an existing shared list instead of typing one out again — e.g. `options_from: social_media_platforms` reuses that list. `options` wins if both are set. |
| `show_if` | no | `{ field: <id>, equals: <value> }`. The field is hidden, not required, and not stored unless the condition is met — matches exactly what the reporter saw. |

## Multi-select

```yaml
    - id: affected_systems
      type: multiselect
      label_en: "Affected systems"
      label_he: "מערכות מושפעות"
      options: [ERP, CRM, Email, Website]
      required: true
```

Renders as a checkbox per option, not a native `<select multiple>` — almost
nobody discovers that Ctrl/Cmd-click is how you pick more than one option in
a browser's multi-select dropdown, so it quietly loses selections. A checkbox
per option has no hidden gesture to miss.

The answer is stored as a list. `required` means at least one option must be
checked; an optional multiselect with nothing checked is stored as an empty
list rather than omitted, matching how an unchecked `checkbox` field always
stores `false` rather than being left out.

## What you get

- **New ticket** shows the questions for whichever category is selected, in an "Additional details" section, in the active language
- **Ticket view** shows the answers the same way, using the same labels
- Required fields, valid `select` choices, and `show_if` conditions are all enforced server-side too — not just hidden in the UI

## Config safety

`category_forms` needs one property in `config_loader.py`:

```python
@property
def category_forms(self):
    return self._config.get('category_forms', {})
```

Unlike most of the properties added so far, **a missing one here won't take
down ticket creation** for your other categories — it logs a clear warning
and the dynamic form section just doesn't appear, rather than breaking
everything. Still add the property, obviously, but this one degrades instead
of failing outright.
