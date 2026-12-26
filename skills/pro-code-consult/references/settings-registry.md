# Settings and actions registry
Propose this when adding one setting, command or action means editing three or more places (check, change command,
settings view, README, site). The aim: **one row plus the code that reads it**.

## Shape

- One table per kind (settings, actions, number limits). A row is plain data: key, kind, default, choices, scopes,
  platforms, what a person says to change it, and the titles shown, in every language the documents use.
- Everything else reads the table: validation, the change command, the settings view, `--help`, the default config,
  the README and site lists. A generator writes the documents; `--check` in CI fails when they differ from the table
  or when the code offers something the table does not list.
- Words stay in the row (or one file read by one function). No sentence about a setting is typed into HTML or a README.
- A platform mark means a recorded run on that system, not "the code exists". Keep that record next to the row.

## Two rules that are not optional

1. **Safety values have no default.** Whether an action is asked first, whether it can be taken back, what loosening
   it means: the field has no default, or the constructor refuses the row. A forgotten field must stop the program,
   never quietly ask less.
2. **The table decides which change needs the user's yes.** Each setting with a change command carries its rule
   (turned off, `ask` to `auto`, an item leaves a list, never). Commands call that rule; they do not branch by name.
   A rule that depends on other settings is still named in the row and handled by that setting's own command.

```python
@dataclass(frozen=True)
class Setting:
    key: str
    default: object
    command: str = ""
    loosens: Callable[[object, object], bool] | None = None   # required when command is set

    def __post_init__(self):
        if self.command and self.loosens is None:
            raise ValueError(f"{self.key}: say which change loosens it (never_loosens when none does)")
```

**Refactor without changing behaviour:** capture `--help`, the settings view and the default config before, compare after, and do not "fix" values on the way. Protections that are not user settings (identity checks, one-time tokens) stay out of the table.
Seen in: ProKaTalk `core/setting_registry.py`, `core/action_registry.py`; pro-linkku `settings_table.py`, `limits.py`.
