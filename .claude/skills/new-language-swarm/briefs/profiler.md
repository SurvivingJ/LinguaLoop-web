

From the Opus check: define a "wrong alternative" relative to the meaning the
exercise sentence fixes, not "in every reading" (a verb plus a concrete noun
always has some literal reading). Say what a row does when there is no real
trap (it is left out). Define graded labels such as full / partial by a test
on both languages' senses.

Where an author note ties one field to another, write it as a `rules` entry on
the dictionary as well, so `validate-dict` checks it on every row. A rule names
a `field` and one of three forms:

- `"required_when": {"plural_type": ["regular", "irregular"]}` — the field must
  be there on those rows; add `"only": true` when it must be absent on the rest.
- `"one_of_field": "wrong_collocates"` — the value is in that list (or equals
  that field).
- `"regex_by": {"field": "art_def_sg", "cases": {"lo": "^(z|gn)"}}` — the value
  matches the pattern chosen by the other field; a value with no case is free.

`"when"` and `"unless"` (`{"field": value or [values]}`) limit a rule to some
rows, and `"note"` is printed with the error. There are no expressions; a rule
that cannot be written this way stays in the note for the reviewer.
