# Symbol file format

Each symbol is one JSON file in `schemcap/library/` (or an extra folder passed
with `--library`). The file name does not matter; `id` must be unique.

```json
{
  "id": "resistor",
  "name": "Resistor",
  "category": "Passives",
  "refPrefix": "R",
  "labelAt": [14, -10],
  "graphics": [
    {"type": "line", "points": [[0, -30], [0, -20]]},
    {"type": "line", "points": [[0, -20], [6, -18.33], [-6, -15], [6, -8.33], [-6, -1.67], [6, 5], [-6, 11.67], [0, 20]]},
    {"type": "line", "points": [[0, 20], [0, 30]]}
  ],
  "pins": [
    {"number": 1, "name": "1", "at": [0, -30]},
    {"number": 2, "name": "2", "at": [0, 30]}
  ],
  "props": [
    {"key": "value", "label": "Resistance", "default": "1k", "unit": "Ω",
     "numeric": true, "required": true, "show": true}
  ],
  "netlist": {"spice": "{refdes} {n1} {n2} {value}"}
}
```

## Coordinates

- Units are scene units; the grid is 10. Y grows downwards.
- The origin (0, 0) is the point the part is placed and rotated about.
- **Pins must sit on the 10-unit grid**, usually at the end of a lead. Graphics
  can use any coordinates.

## Fields

| Field | Meaning |
| --- | --- |
| `id` | Unique key, saved in schematics |
| `baseId` | Only in copies kept inside schematic files: the library id this is an older version of. Not used in library files. |
| `name`, `category`, `description` | Shown in the palette and property panel |
| `refPrefix` | Reference designator prefix (R → R1, R2…) |
| `kind` | `element` (default), `ground` (net 0) or `label` (joins nets by the `net` property) |
| `labelAt` | Which side of the drawing the refdes and shown properties go: right `[14, -10]`, left `[-14, -10]`, above `[0, -20]` or below `[0, 20]`. The editor rotates this with the part and keeps the text clear of the artwork; a side label on a part turned horizontal goes above it. |
| `tag` | Optional short type marker shown with the labels (for example `PIN`, `BALUN`) |
| `graphics` | Drawing primitives, below |
| `pins` | `number` (used in templates as `{n1}`…), `name`, `at`, and optionally `neededWhen`: property values that put the pin to use, such as `{"data": "external"}`. With other values the pin may stay open without a warning. |
| `pinless` | Optional, `true` for an element with no pins at all, such as a substrate definition that other parts refer to by name. Without it a symbol needs at least one pin. |
| `props` | Editable properties, below |
| `netlist.spice` | SPICE template, or omit for parts only the JSON writer handles |
| `netlist.type` | Optional `type` written to the JSON circuit instead of `id`, so several symbols (such as the 2-, 3- and 4-input combiners) can stand for one simulator block. Copies made from the Library menu set it to the original's type, so they simulate as that part; keep the same pin numbers and names. |

## Graphics primitives

| type | fields |
| --- | --- |
| `line` | `points` (polyline) |
| `poly` | `points` (closed), `fill` |
| `rect` | `at` (top-left), `size` [w, h], `fill` |
| `circle` | `center`, `r`, `fill` |
| `arc` | `center`, `r`, `start`, `span` (degrees, counter-clockwise from 3 o'clock as seen on screen; negative span goes clockwise) |
| `text` | `at`, `text`, `size`, `anchor` (`l`, `c`, `r`); always drawn upright |

## Properties

| field | meaning |
| --- | --- |
| `key` | Name used in templates and the JSON circuit |
| `label`, `unit` | Shown in the property panel |
| `default` | Value for new parts |
| `numeric` | Validated as engineering notation (4.7k, 100n, 2.2Meg) |
| `required` | Checks report an error when empty |
| `show` | Displayed next to the symbol on the canvas by default. Each placed part can override this with the tick box beside the property; the override is saved in the schematic as `"show": {"<key>": true/false}` on that component. |
| `choices` | List of allowed values; shown as a drop-down. A property that is not `required` and has no default also gets a blank entry, meaning "not set" |

## SPICE templates

- `{refdes}`, `{n1}`, `{n2}`… (net on pin 1, 2…), `{<prop key>}`.
- `[ … ]` marks an optional part, dropped if any placeholder inside is empty:
  `"{refdes} {n1} {n2} {value}[ IC={ic}]"`.
- `[[` and `]]` write a literal `[` and `]`, for XSPICE vector ports:
  `"A{refdes} [[{n1} {n2}]] ..."`.
- Several lines are allowed (`\n`). Name internal nodes after the part, e.g.
  `{refdes}_a`, so they stay unique.
- To pick a line from a property: `{"by": "state", "closed": "…", "open": "…"}`.
