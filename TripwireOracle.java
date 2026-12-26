import java.util.function.BiConsumer;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.TripWireBlock;
import net.minecraft.world.level.block.TripWireHookBlock;
import net.minecraft.world.phys.Vec3;

public final class TripwireOracle {
    private static final BlockPos A = new BlockPos(4, 4, 5);
    private static final BlockPos B = new BlockPos(9, 4, 5);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            test(add, "tripwire_recheck_shape", TripwireOracle::recheckShape);
            test(add, "tripwire_shears_wear", TripwireOracle::shearsWear);
            test(add, "tripwire_shears_break_without_pulse", TripwireOracle::shearsBreakWithoutPulse);
        });
        net.minecraft.gametest.Main.main(args);
    }

    private static void test(BiConsumer<ResourceKey<Consumer<GameTestHelper>>, Consumer<GameTestHelper>> add,
                             String name, Consumer<GameTestHelper> run) {
        add.accept(ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name)), run);
    }

    private static void recheckShape(GameTestHelper h) {
        var powered = Blocks.TRIPWIRE.defaultBlockState().setValue(TripWireBlock.ATTACHED, true).setValue(TripWireBlock.POWERED, true);
        // Both controls put entities in the block cell, on either side of the actual wire top.
        var sites = new BlockPos[]{A, B, new BlockPos(4, 4, 8), new BlockPos(9, 4, 8)};
        var heights = new double[]{0.4, 0.1, 0.4, 0.6};
        var expectPower = new boolean[]{false, true, true, false};
        for (int i = 0; i < sites.length; i++) {
            var pos = sites[i];
            h.setBlock(pos, powered.setValue(TripWireBlock.ATTACHED, i < 2));
            var at = new Vec3(pos.getX() + 0.5, pos.getY() + heights[i], pos.getZ() + 0.5);
            h.spawn(EntityTypes.ARMOR_STAND, at).setNoGravity(true);
            h.getLevel().scheduleTick(h.absolutePos(pos), Blocks.TRIPWIRE, 1);
        }
        h.runAtTickTime(4, () -> {
            for (int i = 0; i < sites.length; i++) {
                h.assertBlockState(sites[i], powered.setValue(TripWireBlock.ATTACHED, i < 2)
                                   .setValue(TripWireBlock.POWERED, expectPower[i]));
            }
            h.succeed();
        });
    }

    private static void shearsWear(GameTestHelper h) {
        var player = h.makeMockServerPlayerInLevel();
        for (var mode : new GameType[]{GameType.SURVIVAL, GameType.CREATIVE}) {
            player.setGameMode(mode);
            var shears = new ItemStack(Items.SHEARS);
            player.setItemInHand(InteractionHand.MAIN_HAND, shears);
            h.setBlock(A, Blocks.TRIPWIRE);
            h.assertTrue(player.gameMode.destroyBlock(h.absolutePos(A)), "failed to break wire in " + mode);
            h.assertBlockPresent(Blocks.AIR, A);
            h.assertTrue(shears.getDamageValue() == (mode == GameType.SURVIVAL ? 1 : 0),
                         "incorrect shears wear in " + mode);
        }
        h.succeed();
    }

    private static void shearsBreakWithoutPulse(GameTestHelper h) {
        var east = A.east();
        var west = A.west();
        h.setBlock(A.below(), Blocks.STONE);
        h.setBlock(east.east(), Blocks.STONE);
        h.setBlock(west.west(), Blocks.STONE);
        h.setBlock(east, Blocks.TRIPWIRE_HOOK.defaultBlockState().setValue(TripWireHookBlock.FACING, Direction.WEST));
        h.setBlock(west, Blocks.TRIPWIRE_HOOK.defaultBlockState().setValue(TripWireHookBlock.FACING, Direction.EAST));
        h.setBlock(A, Blocks.TRIPWIRE.defaultBlockState().setValue(TripWireBlock.EAST, true).setValue(TripWireBlock.WEST, true));
        h.runAtTickTime(3, () -> {
            h.assertBlockProperty(A, TripWireBlock.ATTACHED, true);
            h.assertBlockProperty(east, TripWireHookBlock.POWERED, false);
            h.assertBlockProperty(west, TripWireHookBlock.POWERED, false);
            var player = h.makeMockServerPlayerInLevel();
            player.setGameMode(GameType.SURVIVAL);
            player.setItemInHand(InteractionHand.MAIN_HAND, new ItemStack(Items.SHEARS));
            h.assertTrue(player.gameMode.destroyBlock(h.absolutePos(A)), "failed to break attached wire");
            h.assertBlockPresent(Blocks.AIR, A);
            h.assertBlockProperty(east, TripWireHookBlock.POWERED, false);
            h.assertBlockProperty(west, TripWireHookBlock.POWERED, false);
            h.succeed();
        });
    }
}
