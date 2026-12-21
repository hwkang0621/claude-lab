# parse-units: parsing time, rate and size values

## Criteria
- **UNITS-001** Time, rate and size values must be finite and not negative. A negative value, a value too large to represent, or an empty string is rejected with an error. Ordinary values with a unit (`1ms`, `1mbit`, `1kb`) parse as before.
