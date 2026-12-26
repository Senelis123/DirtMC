import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.piston.MovingPistonBlock;
import net.minecraft.world.level.block.piston.PistonBaseBlock;

public final class MovingPistonOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("moving_piston_orphan_use"), MovingPistonOracle::orphanUse);
            add.accept(key("moving_piston_break_removes_extended_base"), MovingPistonOracle::breakRemovesExtendedBase);
        });
        net.minecraft.gametest.Main.main(args);
    }
    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
    }
    private static void orphanUse(GameTestHelper h) {
        var orphan = new BlockPos(5,4,5);
        var live = new BlockPos(9,4,5);
        var state = Blocks.MOVING_PISTON.defaultBlockState().setValue(MovingPistonBlock.FACING, Direction.EAST);
        h.setBlock(orphan, state, 2);
        h.setBlock(live, state, 2);
        var level = h.getLevel();
        var livePos = h.absolutePos(live);
        var liveState = level.getBlockState(livePos);
        var facing = liveState.getValue(MovingPistonBlock.FACING);
        level.setBlockEntity(MovingPistonBlock.newMovingBlockEntity(livePos, liveState, Blocks.STONE.defaultBlockState(), facing, true, false));
        h.assertTrue(level.getBlockEntity(h.absolutePos(orphan)) == null, "orphan has no block entity");
        var player = h.makeMockPlayer(GameType.SURVIVAL);
        h.useBlock(orphan, player);
        h.assertBlockPresent(Blocks.AIR, orphan);
        h.useBlock(live, player);
        h.assertBlockPresent(Blocks.MOVING_PISTON, live);
        h.assertTrue(level.getBlockEntity(livePos) != null, "a moving piston with its block entity is kept");
        h.succeed();
    }
    private static void breakRemovesExtendedBase(GameTestHelper h) {
        var base = new BlockPos(5,4,5);
        var front = base.east();
        var idle = new BlockPos(5,4,9);
        var idleFront = idle.east();
        var state = Blocks.PISTON.defaultBlockState().setValue(PistonBaseBlock.FACING, Direction.EAST);
        var moving = Blocks.MOVING_PISTON.defaultBlockState().setValue(MovingPistonBlock.FACING, Direction.EAST);
        h.setBlock(base, state.setValue(PistonBaseBlock.EXTENDED, true), 2);
        h.setBlock(front, moving, 2);
        h.setBlock(idle, state, 2);
        h.setBlock(idleFront, moving, 2);
        var player = h.makeMockServerPlayerInLevel();
        h.assertTrue(player.gameMode.destroyBlock(h.absolutePos(front)), "server player must destroy the moving piston block");
        h.assertBlockPresent(Blocks.AIR, base);
        h.assertTrue(player.gameMode.destroyBlock(h.absolutePos(idleFront)), "server player must destroy the control moving piston block");
        h.assertBlockPresent(Blocks.PISTON, idle);
        h.assertEntityNotPresent(EntityTypes.ITEM);
        h.succeed();
    }
}
