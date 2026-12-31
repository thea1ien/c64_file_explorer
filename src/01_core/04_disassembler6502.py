class Disassembler6502:
	"""Shows the machine language of the C64's 6510 processor, including the undocumented instructions."""
	# One row for each high digit. The names of the undocumented ones, marked with *, are those of the VICE monitor
	_TABLE = """
	BRK:imp ORA:izx *JAM:imp *SLO:izx *NOOP:zp ORA:zp ASL:zp *SLO:zp PHP:imp ORA:imm ASL:acc *ANC:imm *NOOP:abs ORA:abs ASL:abs *SLO:abs
	BPL:rel ORA:izy *JAM:imp *SLO:izy *NOOP:zpx ORA:zpx ASL:zpx *SLO:zpx CLC:imp ORA:aby *NOOP:imp *SLO:aby *NOOP:abx ORA:abx ASL:abx *SLO:abx
	JSR:abs AND:izx *JAM:imp *RLA:izx BIT:zp AND:zp ROL:zp *RLA:zp PLP:imp AND:imm ROL:acc *ANC:imm BIT:abs AND:abs ROL:abs *RLA:abs
	BMI:rel AND:izy *JAM:imp *RLA:izy *NOOP:zpx AND:zpx ROL:zpx *RLA:zpx SEC:imp AND:aby *NOOP:imp *RLA:aby *NOOP:abx AND:abx ROL:abx *RLA:abx
	RTI:imp EOR:izx *JAM:imp *SRE:izx *NOOP:zp EOR:zp LSR:zp *SRE:zp PHA:imp EOR:imm LSR:acc *ASR:imm JMP:abs EOR:abs LSR:abs *SRE:abs
	BVC:rel EOR:izy *JAM:imp *SRE:izy *NOOP:zpx EOR:zpx LSR:zpx *SRE:zpx CLI:imp EOR:aby *NOOP:imp *SRE:aby *NOOP:abx EOR:abx LSR:abx *SRE:abx
	RTS:imp ADC:izx *JAM:imp *RRA:izx *NOOP:zp ADC:zp ROR:zp *RRA:zp PLA:imp ADC:imm ROR:acc *ARR:imm JMP:ind ADC:abs ROR:abs *RRA:abs
	BVS:rel ADC:izy *JAM:imp *RRA:izy *NOOP:zpx ADC:zpx ROR:zpx *RRA:zpx SEI:imp ADC:aby *NOOP:imp *RRA:aby *NOOP:abx ADC:abx ROR:abx *RRA:abx
	*NOOP:imm STA:izx *NOOP:imm *SAX:izx STY:zp STA:zp STX:zp *SAX:zp DEY:imp *NOOP:imm TXA:imp *ANE:imm STY:abs STA:abs STX:abs *SAX:abs
	BCC:rel STA:izy *JAM:imp *SHA:izy STY:zpx STA:zpx STX:zpy *SAX:zpy TYA:imp STA:aby TXS:imp *SHS:aby *SHY:abx STA:abx *SHX:aby *SHA:aby
	LDY:imm LDA:izx LDX:imm *LAX:izx LDY:zp LDA:zp LDX:zp *LAX:zp TAY:imp LDA:imm TAX:imp *LXA:imm LDY:abs LDA:abs LDX:abs *LAX:abs
	BCS:rel LDA:izy *JAM:imp *LAX:izy LDY:zpx LDA:zpx LDX:zpy *LAX:zpy CLV:imp LDA:aby TSX:imp *LAS:aby LDY:abx LDA:abx LDX:aby *LAX:aby
	CPY:imm CMP:izx *NOOP:imm *DCP:izx CPY:zp CMP:zp DEC:zp *DCP:zp INY:imp CMP:imm DEX:imp *SBX:imm CPY:abs CMP:abs DEC:abs *DCP:abs
	BNE:rel CMP:izy *JAM:imp *DCP:izy *NOOP:zpx CMP:zpx DEC:zpx *DCP:zpx CLD:imp CMP:aby *NOOP:imp *DCP:aby *NOOP:abx CMP:abx DEC:abx *DCP:abx
	CPX:imm SBC:izx *NOOP:imm *ISB:izx CPX:zp SBC:zp INC:zp *ISB:zp INX:imp SBC:imm NOP:imp *USBC:imm CPX:abs SBC:abs INC:abs *ISB:abs
	BEQ:rel SBC:izy *JAM:imp *ISB:izy *NOOP:zpx SBC:zpx INC:zpx *ISB:zpx SED:imp SBC:aby *NOOP:imp *ISB:aby *NOOP:abx SBC:abx INC:abx *ISB:abx
	"""
	_MODES = {
		"imp": (1, ""), "acc": (1, " A"), "imm": (2, " #${0:02X}"), "zp": (2, " ${0:02X}"), "zpx": (2, " ${0:02X},X"),
		"zpy": (2, " ${0:02X},Y"), "izx": (2, " (${0:02X},X)"), "izy": (2, " (${0:02X}),Y"), "rel": (2, " ${0:04X}"),
		"abs": (3, " ${0:04X}"), "abx": (3, " ${0:04X},X"), "aby": (3, " ${0:04X},Y"), "ind": (3, " (${0:04X})"),
	}
	_ops = None

	@classmethod
	def _operations(cls):
		if cls._ops is None:
			cls._ops = [(name, *cls._MODES[mode], mode) for name, mode in (entry.split(":") for entry in cls._TABLE.split())]
		return cls._ops

	@classmethod
	def lines(cls, data, address, starts=()):
		"""Disassembles bytes that are loaded at this address. An instruction always begins at the addresses in starts."""
		operations = cls._operations()
		out, pos, starts = [], 0, sorted((start - address) & 0xFFFF for start in starts)
		while pos < len(data):
			while starts and starts[0] <= pos:
				starts.pop(0)
			name, size, shape, mode = operations[data[pos]]
			limit = min(len(data), starts[0]) if starts else len(data)
			at = address + pos & 0xFFFF
			if pos + size > limit: # Cut off by the end of the file, or by code that is known to start here
				size = limit - pos
				raw = data[pos : pos + size]
				text = ".BYTE " + ",".join(f"${byte:02X}" for byte in raw)
			else:
				raw = data[pos : pos + size]
				value = raw[1] if size == 2 else raw[1] | raw[2] << 8 if size == 3 else 0
				if mode == "rel":
					value = at + 2 + (value - 256 if value > 127 else value) & 0xFFFF
				text = name + shape.format(value)
			out.append(f"${at:04X}  {' '.join(f'{byte:02X}' for byte in raw):<8}  {'' if text[0] == '*' else ' '}{text}")
			pos += size
		return out

	@classmethod
	def list_file(cls, found):
		"""Returns the lines for a file, as looked at by BasicProgram.find. BASIC in front of the code is only named."""
		data, load = found["data"], found["load"]
		if load is None:
			return ["; This file is too short to hold machine language."]
		code_at, out = 2, [f"; Load address ${load:04X}, last byte at ${load + len(data) - 3 & 0xFFFF:04X}"]
		entry = found["sys"] - load + 2 if found["sys"] is not None else -1
		starts = [found["sys"]] if 2 <= entry < len(data) else []
		if found["kind"] == "MIX":
			# Some programs hide the code behind a REM, inside the BASIC part
			code_at = min(found["end"], entry) if entry >= 6 else found["end"]
			shown = [line for line in found["lines"] if line[2] < code_at]
			out.append(f"; ${load:04X}-${load + code_at - 3 & 0xFFFF:04X} is BASIC:")
			for number, text, _ in shown[:5]:
				out.append(f";   {number} {BasicProgram.list_line(text, found['dialect'])}"[:74])
			if len(shown) > 5:
				out.append(f";   and {len(shown) - 5} more lines")
			out.append(";")
		elif found["kind"] == "BASIC":
			out += ["; This file only holds BASIC, so what follows is not real machine language", ";"]
		if starts:
			out.append(f"; SYS {found['sys']} starts at ${found['sys']:04X}")
		return out + cls.lines(data[code_at:], load + code_at - 2 & 0xFFFF, starts)
