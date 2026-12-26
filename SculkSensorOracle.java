import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.CalibratedSculkSensorBlock;
import net.minecraft.world.level.block.DaylightDetectorBlock;
import net.minecraft.world.level.block.SculkSensorBlock;
import net.minecraft.world.level.block.state.properties.SculkSensorPhase;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.phys.Vec3;

public final class SculkSensorOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("sculk_sensor_power_and_cooldown"), SculkSensorOracle::ordinary);
            add.accept(key("calibrated_sensor_latches_input_on_emission"), SculkSensorOracle::calibrated);
        });
        net.minecraft.gametest.Main.main(args);
    }
    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
    }
    private static void state(GameTestHelper h, BlockPos pos, SculkSensorPhase phase, int power, int analog) {
        h.assertBlockProperty(pos, SculkSensorBlock.PHASE, phase);
        h.assertBlockProperty(pos, SculkSensorBlock.POWER, power);
        var level = h.getLevel();
        var abs = h.absolutePos(pos);
        var s = level.getBlockState(abs);
        h.assertTrue(s.getAnalogOutputSignal(level, abs, Direction.UP) == analog,
            "sensor comparator should report " + analog + " during " + phase);
    }
    private static void ordinary(GameTestHelper h) {
        var sensor = new BlockPos(5, 4, 5);
        h.setBlock(sensor, Blocks.SCULK_SENSOR.defaultBlockState(), 2);
        var level = h.getLevel();
        var context = GameEvent.Context.of(Blocks.AIR.defaultBlockState());
        level.gameEvent(GameEvent.BLOCK_DESTROY, Vec3.atCenterOf(h.absolutePos(sensor)), context);
        level.gameEvent(GameEvent.BLOCK_DESTROY, Vec3.atCenterOf(h.absolutePos(sensor.east(4))), context);
        h.startSequence().thenExecuteAfter(3, () -> state(h, sensor, SculkSensorPhase.INACTIVE, 0, 0))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.ACTIVE, 8, 12))
            .thenExecuteAfter(29, () -> state(h, sensor, SculkSensorPhase.ACTIVE, 8, 12))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.COOLDOWN, 0, 0))
            .thenExecuteAfter(9, () -> state(h, sensor, SculkSensorPhase.COOLDOWN, 0, 0))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.INACTIVE, 0, 0)).thenSucceed();
    }
    private static void calibrated(GameTestHelper h) {
        var sensor = new BlockPos(1, 4, 3);
        var input = sensor.south();
        var level = h.getLevel();
        var context = GameEvent.Context.of(Blocks.AIR.defaultBlockState());
        h.setBlock(sensor, Blocks.CALIBRATED_SCULK_SENSOR.defaultBlockState().setValue(CalibratedSculkSensorBlock.FACING, h.getTestRotation().rotate(Direction.NORTH)), 2);
        h.setBlock(input, Blocks.REDSTONE_BLOCK.defaultBlockState(), 2);
        level.gameEvent(GameEvent.STEP, Vec3.atCenterOf(h.absolutePos(sensor.east())), context);
        level.gameEvent(GameEvent.EXPLODE, Vec3.atCenterOf(h.absolutePos(sensor.above(12))), context);
        h.runAfterDelay(1, () -> h.setBlock(input, Blocks.DAYLIGHT_DETECTOR.defaultBlockState().setValue(DaylightDetectorBlock.POWER, 7), 2));
        h.startSequence().thenExecuteAfter(11, () -> state(h, sensor, SculkSensorPhase.INACTIVE, 0, 0))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.ACTIVE, 4, 15))
            .thenExecuteAfter(9, () -> state(h, sensor, SculkSensorPhase.ACTIVE, 4, 15))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.COOLDOWN, 0, 0))
            .thenExecuteAfter(9, () -> state(h, sensor, SculkSensorPhase.COOLDOWN, 0, 0))
            .thenExecuteAfter(1, () -> state(h, sensor, SculkSensorPhase.INACTIVE, 0, 0)).thenSucceed();
    }
}
