import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.decoration.painting.Painting;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.gamerules.GameRules;

public final class PaintingOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "painting_support_recheck")),
            PaintingOracle::supportRecheck));
        net.minecraft.gametest.Main.main(args);
    }

    private static Painting paint(GameTestHelper h, BlockPos front) {
        var result = Painting.create(h.getLevel(), h.absolutePos(front), h.getAbsoluteDirection(Direction.NORTH));
        h.assertTrue(result.isPresent(), "painting should fit the open test wall");
        var paint = result.orElseThrow();
        h.assertTrue(h.getLevel().addFreshEntity(paint), "failed to add painting");
        return paint;
    }

    private static int nearbyDrops(GameTestHelper h, Painting p) {
        return h.getLevel().getEntitiesOfClass(ItemEntity.class, p.getBoundingBox().inflate(1.5),
            entity -> entity.getItem().is(Items.PAINTING)).stream().mapToInt(entity -> entity.getItem().getCount()).sum();
    }

    private static void tick(Painting p, int count) {
        for (int i = 0; i < count; i++) p.tick();
    }

    private static void supportRecheck(GameTestHelper h) {
        var rules = h.getLevel().getGameRules();
        var server = h.getLevel().getServer();
        var original = rules.get(GameRules.ENTITY_DROPS);
        try {
            rules.set(GameRules.ENTITY_DROPS, true, server);
            var anchor = new BlockPos(5, 4, 5);
            var edge = anchor.west();
            h.setBlock(anchor, Blocks.STONE);
            h.setBlock(edge, Blocks.STONE);
            var wide = paint(h, anchor.north());
            var size = wide.getVariant().value();
            h.assertTrue(size.width() == 2 && size.height() == 1, "expected exact 2x1 support footprint");
            tick(wide, 101);
            h.assertTrue(!wide.isRemoved(), "intact support survives the first check");
            h.setBlock(edge, Blocks.AIR);
            tick(wide, 100);
            h.assertTrue(!wide.isRemoved(), "missing backing does not remove painting before the next scheduled check");
            tick(wide, 1);
            h.assertTrue(wide.isRemoved(), "missing side backing removes the painting on the 101st tick");
            h.assertTrue(nearbyDrops(h, wide) == 1, "supported-to-detached painting drops exactly one item");

            rules.set(GameRules.ENTITY_DROPS, false, server);
            var diode = new BlockPos(10, 4, 10);
            h.setBlock(diode.below(), Blocks.STONE);
            h.setBlock(diode, Blocks.REPEATER);
            var small = paint(h, diode.north());
            tick(small, 101);
            h.assertTrue(!small.isRemoved(), "redstone diode remains a valid backing even though non-solid");
            h.setBlock(diode, Blocks.AIR);
            tick(small, 101);
            h.assertTrue(small.isRemoved(), "missing diode backing still discards the painting when drops are disabled");
            h.assertTrue(nearbyDrops(h, small) == 0, "disabled entity drops must suppress painting item");
        } finally {
            rules.set(GameRules.ENTITY_DROPS, original, server);
        }
        h.succeed();
    }
}
