import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.decoration.ArmorStand;
import net.minecraft.world.level.block.Blocks;

public final class ArmorStandOracle {
    private static final BlockPos SITE = new BlockPos(5, 3, 5);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "armor_stand_fire_damage")),
            ArmorStandOracle::armorStandFireDamage));
        net.minecraft.gametest.Main.main(args);
    }

    private static void near(GameTestHelper h, float actual, float expected, String message) {
        h.assertTrue(Math.abs(actual - expected) < 0.0001F, message);
    }

    private static ArmorStand place(GameTestHelper h, BlockPos where) {
        h.setBlock(where.below(), Blocks.STONE);
        var at = h.absolutePos(where);
        var stand = new ArmorStand(h.getLevel(), at.getX() + 0.5, at.getY(), at.getZ() + 0.5);
        h.assertTrue(h.getLevel().addFreshEntity(stand), "failed to place the armor stand");
        return stand;
    }

    private static void armorStandFireDamage(GameTestHelper h) {
        var stand = place(h, SITE);
        var level = h.getLevel();
        var damage = level.damageSources();
        float original = stand.getHealth();
        h.assertTrue(!stand.hurtServer(level, damage.inFire(), 19.0F), "ignition returns false");
        h.assertTrue(stand.isOnFire() && stand.getRemainingFireTicks() == 100,
            "first contact should ignite for 100 ticks");
        near(h, stand.getHealth(), original, "first contact cannot lower health");
        h.assertTrue(!stand.hurtServer(level, damage.campfire(), 19.0F), "campfire contact returns false");
        near(h, stand.getHealth(), original - 0.15F, "second contact deals fixed 0.15 damage");
        h.assertTrue(!stand.hurtServer(level, damage.onFire(), 19.0F), "burn returns false");
        near(h, stand.getHealth(), original - 0.15F - 4.0F, "burn deals fixed 4 damage");
        h.assertTrue(!stand.isRemoved(), "nonlethal fire should leave the stand in the world");

        stand.setHealth(4.5F);
        h.assertTrue(!stand.hurtServer(level, damage.onFire(), 0.01F), "lethal burn returns false");
        h.assertTrue(stand.isRemoved(), "burn should break the stand at the 0.5 threshold");
        var edge = place(h, SITE.offset(2, 0, 0));
        edge.setHealth(0.5F);
        h.assertTrue(!edge.hurtServer(level, damage.onFire(), 19.0F), "threshold burn returns false");
        h.assertTrue(!edge.isRemoved(), "a burn does not apply if health begins at 0.5");
        near(h, edge.getHealth(), 0.5F, "threshold burn cannot change health");
        h.succeed();
    }
}
