import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SculkCatalystBlock;
import net.minecraft.world.level.block.entity.SculkCatalystBlockEntity;

public final class SculkCatalystOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "sculk_catalyst_absorbs_mob_experience")),
            SculkCatalystOracle::absorbsMobExperience));
        net.minecraft.gametest.Main.main(args);
    }

    private static boolean pulse(GameTestHelper h, BlockPos where) {
        return h.getLevel().getBlockState(h.absolutePos(where)).getValue(SculkCatalystBlock.PULSE);
    }

    private static int charge(GameTestHelper h, BlockPos where) {
        var catalyst = h.getBlockEntity(where, SculkCatalystBlockEntity.class);
        var tag = catalyst.saveWithFullMetadata(h.getLevel().registryAccess());
        var cursors = tag.getListOrEmpty("cursors");
        var charge = 0;
        for (int i = 0; i < cursors.size(); i++) charge += cursors.getCompoundOrEmpty(i).getIntOr("charge", 0);
        return charge;
    }

    private static void absorbsMobExperience(GameTestHelper h) {
        var level = h.getLevel();
        var near = new BlockPos(5, 4, 5);
        var farther = new BlockPos(10, 4, 5);
        var outOfRange = new BlockPos(14, 4, 14);
        for (var where : new BlockPos[]{near, farther, outOfRange}) h.setBlock(where, Blocks.SCULK_CATALYST);
        var mob = h.spawnWithNoFreeWill(EntityTypes.ZOMBIE, new BlockPos(6, 4, 5));
        var amount = mob.getExperienceReward(level, null);
        h.assertTrue(amount > 0, "selected adult zombie must provide an experience reward");
        h.kill(mob);
        h.assertTrue(mob.wasExperienceConsumed(), "nearby catalyst must consume the victim experience");
        h.assertTrue(pulse(h, near), "closest catalyst must bloom immediately");
        h.assertTrue(!pulse(h, farther), "second catalyst in range must not bloom for already consumed experience");
        h.assertTrue(!pulse(h, outOfRange), "out-of-range catalyst must remain idle");
        h.assertTrue(charge(h, near) == amount, "closest catalyst must persist exactly the mob reward as charge");
        h.assertTrue(charge(h, farther) == 0, "second catalyst must not gain duplicate charge");
        h.runAfterDelay(7, () -> h.assertTrue(pulse(h, near), "pulse should still be live before tick eight"));
        h.runAfterDelay(9, () -> {
            h.assertTrue(!pulse(h, near), "scheduled tick should clear the eight-tick bloom");
            h.succeed();
        });
    }
}
