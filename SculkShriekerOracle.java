import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SculkShriekerBlock;
import net.minecraft.world.level.block.entity.SculkShriekerBlockEntity;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.phys.Vec3;

public final class SculkShriekerOracle {
    public static void main(String[] args) throws Exception {
        ResourceKey<Consumer<GameTestHelper>> key = ResourceKey.create(Registries.TEST_FUNCTION,
            Identifier.fromNamespaceAndPath("dirtmc", "sculk_shrieker_filters_and_shriek_duration"));
        TestFunctionLoader.registerLoader(add -> add.accept(key, SculkShriekerOracle::test));
        net.minecraft.gametest.Main.main(args);
    }
    private static void gameEvent(GameTestHelper h, Holder<GameEvent> event, BlockPos pos, GameEvent.Context context) {
        h.getLevel().gameEvent(event, Vec3.atCenterOf(h.absolutePos(pos)), context);
    }
    private static void test(GameTestHelper h) {
        var pos = new BlockPos(4, 4, 4);
        var wool = pos.east(2);
        var click = GameEvent.SCULK_SENSOR_TENDRILS_CLICKING;
        h.setBlock(pos, Blocks.SCULK_SHRIEKER.defaultBlockState().setValue(SculkShriekerBlock.CAN_SUMMON, false), 2);
        var player = h.makeMockServerPlayerInLevel();
        var context = GameEvent.Context.of(player);
        Runnable quiet = () -> h.assertBlockProperty(pos, SculkShriekerBlock.SHRIEKING, false);
        Runnable shriek = () -> h.assertBlockProperty(pos, SculkShriekerBlock.SHRIEKING, true);
        gameEvent(h, click, pos.east(4), GameEvent.Context.of(Blocks.AIR.defaultBlockState()));
        h.startSequence()
            .thenExecuteAfter(6, () -> { quiet.run(); gameEvent(h, GameEvent.STEP, pos.east(4), context); })
            .thenExecuteAfter(6, () -> { quiet.run(); gameEvent(h, click, pos.east(9), context); })
            .thenExecuteAfter(10, () -> { quiet.run(); h.setBlock(wool, net.minecraft.core.registries.BuiltInRegistries.BLOCK.getValue(Identifier.fromNamespaceAndPath("minecraft", "white_wool")).defaultBlockState(), 2); gameEvent(h, click, pos.east(4), context); })
            .thenExecuteAfter(6, () -> { quiet.run(); h.setBlock(wool, Blocks.STONE.defaultBlockState(), 2); gameEvent(h, click, pos.east(8), context); })
            .thenExecuteAfter(7, quiet)
            .thenExecuteAfter(1, () -> {
                shriek.run();
                var saved = h.getBlockEntity(pos, SculkShriekerBlockEntity.class).saveWithFullMetadata(h.getLevel().registryAccess());
                h.assertTrue(saved.getIntOr("warning_level", 0) == 0, "a non-summoning shrieker has no warning");
            })
            .thenExecuteAfter(89, shriek)
            .thenExecuteAfter(1, quiet)
            .thenSucceed();
    }
}
