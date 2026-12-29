import os
import tempfile

# 在任何 app 模块导入前设置测试环境
_tmp = tempfile.mkdtemp(prefix="virtbridge-test-")
os.environ["VB_STORE"] = "memory"
os.environ["VB_ALLOW_ANON"] = "0"
os.environ["VB_DATA_DIR"] = _tmp
os.environ["VB_DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
