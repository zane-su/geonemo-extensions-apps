"""Build a separate Next.js Console from the pinned, untouched upstream source."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from .bootstrap import npm_ci, run
from .settings import BASE, REV, ROOT, SRC

SOURCE = SRC / "reference/application/console"
PATCHES = ROOT / "geoext/console"


def replace(work, name, before, after):
    path = work / name
    text = path.read_text()
    if text.count(before) != 1:
        raise ValueError(f"Review the upstream Console change in {name}")
    path.write_text(text.replace(before, after))


def overlay(work):
    shutil.copytree(PATCHES / "tasks", work / "app/tasks")
    for name in ["LocalGeo.tsx", "EarthCatalog.tsx"]:
        shutil.copyfile(PATCHES / name, work / "components" / name)
    skill = "app/skills-tools/page.tsx"
    replace(
        work,
        skill,
        '"use client";',
        '"use client";\nimport { EarthCatalog } from "@/components/EarthCatalog";',
    )
    replace(work, skill, "      {error &&", "      <EarthCatalog />\n      {error &&")
    replace(
        work,
        "app/page.tsx",
        "const SURFACES = [",
        'const SURFACES = [\n  { href: "/tasks", title: "任务中心 · Task center", blurb: "影像检索、分割、质量筛选和时序分析" },',
    )
    shell = "components/shell.tsx"
    replace(
        work,
        shell,
        '"use client";',
        '"use client";\nimport { LocalLanguage, useLocalGeo } from "@/components/LocalGeo";',
    )
    replace(
        work, shell, "import { ExternalLink, Menu }", "import { ExternalLink, Menu, ListChecks }"
    )
    replace(
        work,
        shell,
        "...navigationFor(capabilities),",
        """...navigationFor(capabilities).map(group => group.title !== "Service plane" ? group : {
      ...group, items: [group.items[0], {href:"/tasks", label:"Task center", icon:ListChecks}, ...group.items.slice(1)]
    }),""",
    )
    replace(
        work,
        shell,
        "const pathname = usePathname();",
        "const {tr} = useLocalGeo();\n  const pathname = usePathname();",
    )
    replace(work, shell, "{group.title}</span>", "{tr(group.title)}</span>")
    replace(work, shell, "{item.label}</Link>", "{tr(item.label)}</Link>")
    replace(
        work,
        shell,
        '<nav className="flex flex-col gap-4">',
        '<nav className="flex flex-col gap-4"><div className="px-2"><LocalLanguage /></div>',
    )


def build():
    root = BASE / "ui"
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix="stage-", dir=root) as tmp:
        work = Path(tmp) / "console"
        shutil.copytree(
            SOURCE,
            work,
            ignore=shutil.ignore_patterns(".next", "node_modules", ".env*", "*.tsbuildinfo"),
        )
        overlay(work)
        npm_ci(work, BASE / "cache/npm")
        run(["node", "scripts/collect-attribution.mjs", work, Path(tmp) / "notices"], cwd=work)
        run(["node", "node_modules/vitest/vitest.mjs", "run", "app/tasks/tasks.test.ts"], cwd=work)
        os.environ.update(NODE_ENV="production", NEXT_PUBLIC_GEONEMO_SERVICES_GIT_SHA=REV)
        run(["npm", "run", "build", "--", "--webpack"], cwd=work)
        folder = work / ".next/standalone"
        if not (folder / "server.js").is_file():
            raise RuntimeError("Incomplete standalone Console")
        shutil.copytree(work / ".next/static", folder / ".next/static", dirs_exist_ok=True)
        shutil.copytree(work / "public", folder / "public", dirs_exist_ok=True)
        for f in ["LICENSE", "NOTICE"]:
            shutil.copyfile(work / f, folder / f)
        (Path(tmp) / "notices").rename(folder / "third-party-notices")
        (folder / ".amd-ready").write_text(REV + "\n")
        release = root / ("build-" + Path(tmp).name[6:])
        folder.rename(release)
        stage = root / ("current-" + release.name)
        stage.symlink_to(release.name, target_is_directory=True)
        stage.replace(root / "current")
    print("Console ready. Run python3 appctl.py start console")
