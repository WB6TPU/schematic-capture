# JSON circuit format (solver input)

`File > Export JSON circuit` and `schemcap-netlist -f json` write the neutral
circuit description below. It is the intended input for the custom Python
solver. Every placed element is included, whether or not it has a SPICE
template.

```json
{
  "format": "schemcap-circuit",
  "version": 1,
  "title": "RC low-pass",
  "ground": "0",
  "nets": ["0", "IN", "OUT"],
  "elements": [
    {
      "refdes": "R1",
      "type": "resistor",
      "pins": [
        {"number": 1, "name": "1", "net": "OUT"},
        {"number": 2, "name": "2", "net": "IN"}
      ],
      "props": {"value": "1k"}
    }
  ],
  "directives": ".ac dec 20 10 1Meg",
  "modelFiles": []
}
```

- `type` is the symbol id (see `schemcap/library/*.json` for each type's pins
  and properties), unless the symbol sets `netlist.type`; then it is that value.
  For example `combiner3` and `combiner4` export as `combiner`.
- Property values are strings exactly as typed. Use
  `schemcap.core.values.parse_value` to turn "4.7k" or "2.2Meg" into floats.
- Net `0` is ground. Labelled nets keep their label; others are `N001`, `N002`…
  numbered by position, so names stay stable between exports.
- Pins with nothing connected get a net of their own.

Inside Python the same data is available without a file:
`schemcap.core.netlist.build_circuit(schematic, library)` returns a `Circuit`
with `elements` (each with `refdes`, `symbol_id`, `pins`, `props`) and `nets`.
