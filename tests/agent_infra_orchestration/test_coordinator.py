import asyncio
import pytest
from src.agent_infra_orchestration.coordinator import TaskPlanner, TaskStatus


@pytest.fixture
def planner():
    return TaskPlanner()


@pytest.mark.asyncio
async def test_decompose_task(planner):
    """Test that tasks are properly decomposed into subtasks."""
    # Test with a report writing task
    plan = planner.decompose_task("Write a report on AI ethics")
    assert plan.description == "Write a report on AI ethics"
    assert len(plan.subtasks) == 4
    assert "research" in plan.subtasks
    assert "outline" in plan.subtasks
    assert "draft" in plan.subtasks
    assert "review" in plan.subtasks
    
    # Check dependencies
    assert plan.subtasks["outline"].dependencies == ["research"]
    assert plan.subtasks["draft"].dependencies == ["outline"]
    assert plan.subtasks["review"].dependencies == ["draft"]
    
    # Test with a project building task
    plan2 = planner.decompose_task("Build a web project")
    assert plan2.description == "Build a web project"
    assert len(plan2.subtasks) == 4
    assert "setup" in plan2.subtasks
    assert "code" in plan2.subtasks
    assert "test" in plan2.subtasks
    assert "deploy" in plan2.subtasks
    
    # Test with a generic task
    plan3 = planner.decompose_task("Complete a complex task")
    assert plan3.description == "Complete a complex task"
    assert len(plan3.subtasks) == 3
    assert "step1" in plan3.subtasks
    assert "step2" in plan3.subtasks
    assert "step3" in plan3.subtasks


@pytest.mark.asyncio
async def test_execute_plan(planner):
    """Test that plans are executed correctly."""
    # Create a plan
    plan = planner.decompose_task("Write a report on AI ethics")
    plan_id = plan.id
    
    # Execute the plan
    executed_plan = await planner.execute_plan(plan_id)
    
    # Verify all subtasks are completed
    for subtask_id, subtask in executed_plan.subtasks.items():
        assert subtask.status == TaskStatus.COMPLETED
        assert subtask.result is not None
    
    # Verify the plan itself is completed
    assert executed_plan.status == TaskStatus.COMPLETED


@pytest.mark.asyncio
async def test_execute_plan_not_found(planner):
    """Test error handling when plan is not found."""
    with pytest.raises(ValueError, match="Plan with id non_existent_plan not found"):
        await planner.execute_plan("non_existent_plan")
