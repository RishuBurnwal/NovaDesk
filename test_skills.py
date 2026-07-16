"""Live test: test all NovaDesk skills including new automation skill."""
import sys, asyncio, os
sys.path.insert(0, '.')
import skills

# ANSI colors won't work on Windows cmd, use plain text
def header(msg):
    print(f"\n{'='*60}")
    print(f"  {msg}")
    print('='*60)

async def main():
    loaded = skills.load_all()
    
    header(f"SKILLS LOADED: {len(loaded)}")
    for s in loaded:
        name = s.get("name", "?")
        desc = s.get("description", "")[:55]
        trigger = s.get("trigger", "")[:40]
        print(f"  [{name}]")
        print(f"     desc: {desc}")
        print(f"     trigger: {trigger}")
        print()

    header("TRIGGER MATCHING TEST")
    tests = [
        ("/notepad",                  "notepad_hello_world"),
        ("/fill_form",                "fill_form"),
        ("open calculator",           "system_automation"),
        ("/open notepad",             "system_automation"),
        ("/selfmode",                 "system_automation"),
        ("/calc 2+2",                 "calculator"),
        ("/timer 3 minutes",          "timer"),
        ("form bharo",               "fill_form"),
        ("type hello world in notepad","mouse_keyboard_automation"),
        ("/automate notepad",         "mouse_keyboard_automation"),
        ("/automate mouse",           "mouse_keyboard_automation"),
        ("move mouse demo",           "mouse_keyboard_automation"),
    ]
    
    all_pass = True
    for inp, expected in tests:
        m = skills.match(inp)
        got = m["name"] if m else "NO MATCH"
        status = "PASS" if got == expected else "FAIL"
        if status == "FAIL":
            all_pass = False
        print(f"  [{status}] {inp!r:40} -> {got}")
    
    header("HANDLER LIVE TEST (no UI needed)")
    
    # Test calc
    print("\n[TEST] Calculator skill: /calc 10 * 5 + 3")
    s = skills.match("/calc 10 * 5 + 3")
    if s:
        r = await s["handler"]("/calc 10 * 5 + 3", None)
        print(f"  Result: {r.encode('ascii', errors='replace').decode()}")
    
    # Test system_automation help
    print("\n[TEST] System automation: /open")
    s = skills.match("/open calculator")
    if s:
        r = await s["handler"]("/open calculator", None)
        print(f"  Result: {r[:80].encode('ascii', errors='replace').decode()}")

    # Test automation skill help
    print("\n[TEST] Mouse automation: /automate (help)")
    s = skills.match("/automate")
    if s:
        r = await s["handler"]("/automate", None)
        print(f"  Result preview: {r[:150].encode('ascii', errors='replace').decode()}")
    else:
        # Try directly
        s2 = next((x for x in loaded if x.get("name") == "mouse_keyboard_automation"), None)
        if s2:
            r = await s2["handler"]("/automate", None)
            print(f"  Result preview: {r[:150].encode('ascii', errors='replace').decode()}")

    header("COMMAND PALETTE ROUTING TEST")
    palette_cmds = ["/fill_form", "/notepad", "/automate", "/calc", "/timer", "/open", "/selfmode"]
    for cmd in palette_cmds:
        m = skills.match(cmd)
        print(f"  Palette '{cmd}' -> {m['name'] if m else 'LLM fallback'}")
    
    header(f"RESULT: {'ALL TESTS PASSED' if all_pass else 'SOME TESTS FAILED'}")

asyncio.run(main())
