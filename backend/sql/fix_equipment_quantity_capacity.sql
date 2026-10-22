-- 一次性修复：设备库存不允许超过所属实验室容量（对齐 EquipmentService 校验）
-- 种子数据里存在 quantity > capacity 的超标行，统一截到容量值
UPDATE equipment e JOIN lab l ON e.lab_id = l.id
SET e.quantity = l.capacity
WHERE e.quantity > l.capacity;
