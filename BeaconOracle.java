import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.util.ARGB;
import net.minecraft.world.level.block.BeaconBeamBlock;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.BeaconBlockEntity;

public final class BeaconOracle {
    private static final BlockPos SITE = new BlockPos(5, 3, 5);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "beacon_lifecycle_and_beam")),
            BeaconOracle::beaconLifecycleAndBeam));
        net.minecraft.gametest.Main.main(args);
    }

    private static void beaconLifecycleAndBeam(GameTestHelper h) {
        for (int x = -1; x <= 1; x++) {
            for (int z = -1; z <= 1; z++) {
                h.setBlock(SITE.offset(x, -1, z), Blocks.IRON_BLOCK);
            }
        }
        h.setBlock(SITE, Blocks.BEACON);
        var first = h.getBlockEntity(SITE, BeaconBlockEntity.class);
        var absolute = h.absolutePos(SITE);
        h.setBlock(SITE.above(), Blocks.BEDROCK);
        h.setBlock(SITE.above(2), Blocks.STAINED_GLASS_PANE.red());
        var upper = SITE.above(5);
        h.setBlock(upper, Blocks.TINTED_GLASS);
        h.runAfterDelay(86, () -> {
            h.assertTrue(first.getBeamSections().isEmpty(), "tinted glass must block the beam");
            h.setBlock(upper, Blocks.STAINED_GLASS.blue());
            h.runAfterDelay(86, () -> {
                var sections = first.getBeamSections();
                h.assertTrue(sections.size() == 3, "clear beam must contain three sections");
                int red = ((BeaconBeamBlock) Blocks.STAINED_GLASS_PANE.red()).getColor();
                int blue = ((BeaconBeamBlock) Blocks.STAINED_GLASS.blue()).getColor();
                System.out.printf("Beacon oracle colors: red=%08x blue=%08x blended=%08x%n",
                    red, blue, ARGB.average(red, blue));
                h.assertTrue(sections.get(0).getHeight() == 2,
                    "bedrock must extend the white section without blocking the beam");
                h.assertTrue(sections.get(1).getColor() == red && sections.get(1).getHeight() == 3,
                    "pane and following air must form a red section");
                h.assertTrue(sections.get(2).getColor() == ARGB.average(red, blue),
                    "blue glass must blend with the previous red section");
                h.setBlock(SITE.above(), Blocks.STONE);
                h.runAfterDelay(5, () -> {
                    h.assertTrue(first.getBeamSections().isEmpty(), "stone must occlude an active beam");
                    h.setBlock(SITE, Blocks.AIR);
                    h.assertTrue(first.isRemoved() && h.getLevel().getBlockEntity(absolute) == null,
                        "removal must detach the old block entity");
                    h.setBlock(SITE, Blocks.BEACON);
                    var replacement = h.getBlockEntity(SITE, BeaconBlockEntity.class);
                    h.assertTrue(replacement != first && !replacement.isRemoved(),
                        "replacement must get a fresh block entity");
                    h.succeed();
                });
            });
        });
    }
}
