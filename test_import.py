
#!/usr/bin/env python
# -*- coding: utf-8 -*-
import sys
import os

base_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, base_dir)
sys.path.insert(0, os.path.join(base_dir, 'src'))

print("sys.path:", sys.path[:3])
print()

try:
    import agent_infra_access
    print("✓ agent_infra_access 导入成功")
except Exception as e:
    print(f"✗ agent_infra_access 导入失败: {e}")

try:
    from agent_infra_access.routing import engine
    print("✓ engine 导入成功")
except Exception as e:
    print(f"✗ engine 导入失败: {e}")

try:
    from agent_infra_access.routing.engine import RoutingEngine
    print("✓ RoutingEngine 导入成功")
except Exception as e:
    print(f"✗ RoutingEngine 导入失败: {e}")

try:
    from agent_infra_access.channels.dingtalk import DingTalkChannelAdapter
    print("✓ DingTalkChannelAdapter 导入成功")
except Exception as e:
    import traceback
    print(f"✗ DingTalkChannelAdapter 导入失败:")
    traceback.print_exc()
