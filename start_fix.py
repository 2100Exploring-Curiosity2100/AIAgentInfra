
import sys
import os

# 添加当前目录和src目录到路径
sys.path.insert(0, os.path.abspath('.'))
sys.path.insert(0, os.path.abspath('src'))

# 现在可以正常导入了
import uvicorn
from src.agent_infra_access.api.main import app

if __name__ == "__main__":
    uvicorn.run(
        "src.agent_infra_access.api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
