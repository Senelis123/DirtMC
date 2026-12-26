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
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("sculk_catalyst_absorbs_mob_experience"), SculkCatalystOracle::absorbsMobExperience);
            add.accept(key("sculk_catalyst_zero_charge_bloom"), SculkCatalystOracle::zeroChargeBloom);
            add.accept(key("sculk_catalyst_spreads_to_stone"), SculkCatalystOracle::spreadsToStone);
        });
        net.minecraft.gametest.Main.main(args);
    }

    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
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
    private static void zeroChargeBloom(GameTestHelper h) {
        var where = new BlockPos(5, 4, 5);
        h.setBlock(where, Blocks.SCULK_CATALYST);
        var cow = h.spawnWithNoFreeWill(EntityTypes.COW, new BlockPos(6, 4, 5));
        cow.setBaby(true);
        h.assertTrue(!cow.shouldDropExperience(), "baby cow must not be experience-eligible");
        h.kill(cow);
        h.assertTrue(cow.wasExperienceConsumed(), "catalyst claims even the ineligible death");
        h.assertTrue(pulse(h, where), "ineligible death still pulses the nearby catalyst");
        h.assertTrue(charge(h, where) == 0, "no charge created for an ineligible death");
        h.succeed();
    }

    private static void spreadsToStone(GameTestHelper h) {
        var where = new BlockPos(5, 4, 5);
        var death = new BlockPos(8, 4, 5);
        h.setBlock(where, Blocks.SCULK_CATALYST);
        for (int dx = -1; dx <= 1; dx++) {
            for (int dz = -1; dz <= 1; dz++) h.setBlock(death.offset(dx, -1, dz), Blocks.STONE);
        }
        var mob = h.spawnWithNoFreeWill(EntityTypes.ZOMBIE, death);
        h.kill(mob);
        h.assertTrue(pulse(h, where) && charge(h, where) > 0, "death starts a live charge cursor");
        h.runAfterDelay(12, () -> {
            var stoneConverted = false;
            for (int dx = -1; dx <= 1; dx++) {
                for (int dz = -1; dz <= 1; dz++) {
                    if (h.getBlockState(death.offset(dx, -1, dz)).is(Blocks.SCULK)) stoneConverted = true;
                }
            }
            h.assertTrue(stoneConverted, "live cursor must turn at least one adjacent stone support into sculk");
            h.succeed();
        });
    }

}
