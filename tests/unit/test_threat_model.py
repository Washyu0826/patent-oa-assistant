"""docs/THREAT_MODEL.md says which test stands for each attack. It has to stay true."""

import re

from tests.conftest import _REPO_ROOT, attack_list


def test_every_test_the_attack_list_names_is_there():
    named = attack_list()
    assert len(named) > 40
    there = {
        (file.stem, name)
        for file in (_REPO_ROOT / "tests").rglob("test_*.py")
        for name in re.findall(r"^(?:async )?def (test_\w+)", file.read_text(encoding="utf-8"), re.M)
    }
    assert not named - there


def test_every_attack_has_a_test():
    text = (_REPO_ROOT / "docs" / "THREAT_MODEL.md").read_text(encoding="utf-8")
    rows = [row for row in text.split("## 4.")[1].split("## 5.")[0].splitlines() if row.startswith("| ")]
    attacks = [row for row in rows if not row.startswith("| 攻擊 |")]
    assert len(attacks) > 25
    assert not [row for row in attacks if not re.search(r"`test_\w+::|\.spec\.js`|`check_installation", row)]
