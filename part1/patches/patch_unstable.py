p = "src/heat_serial.cpp"
s = open(p).read()
lines = s.split("\n")
last_inc = max(i for i, l in enumerate(lines) if l.startswith("#include"))
lines.insert(last_inc + 1, "\nstatic bool allow_unstable = false;  // Task 6.7 only: allows r > 0.25")
s = "\n".join(lines)
a = '            std::string arg = argv[k];\n'
assert a in s
s = s.replace(a, a + '            if (arg == "--allow-unstable") { allow_unstable = true; continue; }\n', 1)
b = "r <= 0 || r > 0.25)"
assert b in s
s = s.replace(b, "r <= 0 || (r > 0.25 && !allow_unstable))", 1)
open(p, "w").write(s)
