"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, *modules):
        """打开写事务；可一次纳入多个模块，嵌套调用复用同一事务与快照。

        巡塘撤回、设备完工与交接回执必须在同一事务内落库，任一步失败整体
        回滚；内层 ``edit`` 只登记模块、不重复提交，避免嵌套连接争锁。
        """
        names = tuple(dict.fromkeys(modules))
        active = self.active.get()
        if active is not None:
            db, _primary, snapshots = active
            for name in names:
                if name not in snapshots:
                    snapshots[name] = self.read(db, name)
            yield
            return
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snapshots = {name: self.read(db, name) for name in names}
            token = self.active.set((db, names[0], snapshots))
            try:
                yield
                for name, records in snapshots.items():
                    db.execute(
                        "INSERT OR REPLACE INTO modules(name, records) VALUES(?,?)",
                        (name, json.dumps(records, ensure_ascii=False)),
                    )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, snapshots = active
            if module in snapshots:
                return snapshots[module]
            return self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()


def reset_store() -> "Store":
    """按当前 WORKBENCH_DB 就地重建单例，供测试在独立临时库之间切换。

    服务以 ``from app.store import store`` 绑定名字，重新绑定全局不会生效，
    因此对同一对象重新执行初始化：路径、上下文变量与建表全部刷新。
    """
    store.__init__()
    return store
