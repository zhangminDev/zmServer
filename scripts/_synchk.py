import py_compile, sys
try:
    py_compile.compile(r'D:\workspace\zmServer\scripts\build_monster_dna.py', doraise=True)
    print("OK - no syntax errors")
except py_compile.PyCompileError as e:
    print(f"SYNTAX ERROR: {e}")
    sys.exit(1)
