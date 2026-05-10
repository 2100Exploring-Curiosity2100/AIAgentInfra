
#!/usr/bin/env python
# -*- coding: utf-8 -*-
import sys
import os

# 添加路径
base_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, base_dir)
sys.path.insert(0, os.path.join(base_dir, 'src'))

# 现在导入和运行
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "src.agent_infra_access.api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
