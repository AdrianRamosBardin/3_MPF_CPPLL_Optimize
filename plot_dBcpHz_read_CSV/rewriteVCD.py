from pathlib import Path

input_file = "mpfb_cppll1"
output_file = input_file + "_surfer"

input_file = input_file + ".vcd"
output_file = output_file + ".vcd"

input_file = Path(input_file)
output_file = Path(output_file)

real_ids = set()
in_definitions = True

converted = 0
dropped = 0

with input_file.open("r", errors="replace") as fin, \
     output_file.open("w", newline="\n") as fout:

    for line_number, line in enumerate(fin, start=1):
        stripped = line.strip()

        # A declaration has the form:
        # $var real <width> <identifier> <name> $end
        if in_definitions and stripped.startswith("$var "):
            fields = stripped.split()

            if len(fields) >= 5 and fields[1] in {"real", "realtime"}:
                real_ids.add(fields[3])

        if stripped == "$enddefinitions $end":
            in_definitions = False

        # String and real value changes have the form:
        # s<value> <identifier>
        # r<value> <identifier>
        if not in_definitions and stripped.startswith("s"):
            fields = stripped.split(maxsplit=1)

            if len(fields) == 2:
                value_token, identifier = fields
                value_text = value_token[1:]

                if identifier in real_ids:
                    try:
                        float(value_text)
                    except ValueError:
                        # Invalid for a real variable, e.g. s0x0
                        # Do not fabricate a replacement value.
                        dropped += 1
                        '''
                        print(
                            f"Dropping invalid real update at line "
                            f"{line_number}: {stripped}"
                        )
                        '''
                        continue
                    else:
                        line = f"r{value_text} {identifier}\n"
                        converted += 1

        fout.write(line)

print(f"Real identifiers found: {len(real_ids)}")
print(f"Numeric string updates converted: {converted}")
print(f"Invalid real updates dropped: {dropped}")
print(f"Output written to: {output_file}")