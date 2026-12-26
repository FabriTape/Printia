## Summary

<!-- Briefly describe what this PR changes and why. -->

## Related Issue

<!-- Link any related issue, e.g. Closes #1 -->

## Type of Change

- [ ] Bug fix (non-breaking change that fixes an issue)
- [ ] New feature (non-breaking change that adds functionality)
- [ ] Translation / localization
- [ ] Documentation update
- [ ] Refactor / performance / test improvement

## Verification Checklist

- [ ] `python3 -m py_compile printia.py hp_scan_gui.py printia/*.py` succeeds
- [ ] `python3 -m unittest discover -s tests -v` passes completely
- [ ] No new external network calls, login prompts, or telemetry introduced
- [ ] RAM footprint stays lightweight (< 45 MB idle / passes RSS test)
- [ ] Emojis remain restricted to the 3 main module tab buttons only

## Hardware / Environment Tested (if applicable)

- Distro & Desktop Environment (e.g., Debian 12 + LXQt):
- Scanner / Printer model (if tested on real hardware):
