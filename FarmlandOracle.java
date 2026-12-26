import java.util.function.BiConsumer;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.level.gamerules.GameRules;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.context.UseOnContext;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FarmlandBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

public final class FarmlandOracle {
    private static final BlockPos SOIL = new BlockPos(6, 3, 6);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            test(add, "watering", FarmlandOracle::watering);
            test(add, "conversion_displaces", FarmlandOracle::conversionDisplaces);
            test(add, "tool_shield_priority", FarmlandOracle::toolShieldPriority);
            test(add, "tilling_constraints", FarmlandOracle::tillingConstraints);
            test(add, "scheduled_conversions", FarmlandOracle::scheduledConversions);
            test(add, "trample_displaces", FarmlandOracle::trampleDisplaces);
        });
        net.minecraft.gametest.Main.main(args);
    }

    private static void test(BiConsumer<ResourceKey<Consumer<GameTestHelper>>, Consumer<GameTestHelper>> register,
                             String name, Consumer<GameTestHelper> check) {
        register.accept(ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name)), check);
    }

    private static void setMoisture(GameTestHelper h, int value) {
        h.setBlock(SOIL, Blocks.FARMLAND.defaultBlockState().setValue(FarmlandBlock.MOISTURE, value));
    }

    private static void expectMoisture(GameTestHelper h, int value) {
        h.assertBlockState(SOIL, Blocks.FARMLAND.defaultBlockState().setValue(FarmlandBlock.MOISTURE, value));
    }

    private static void watering(GameTestHelper h) {
        setMoisture(h, 0);
        var inside = SOIL.offset(4, 1, 4);
        var outside = SOIL.offset(-5, 0, 0);
        var below = SOIL.offset(4, -1, 4);
        h.setBlock(inside, Blocks.WATER);
        h.randomTick(SOIL);
        expectMoisture(h, 7);
        h.setBlock(inside, Blocks.AIR);
        h.setBlock(outside, Blocks.WATER);
        h.setBlock(below, Blocks.WATER);
        h.randomTick(SOIL);
        expectMoisture(h, 6);
        h.setBlock(below, Blocks.AIR);
        h.setBlock(outside, Blocks.AIR);
        var logged = SOIL.offset(-4, 0, 0);
        h.setBlock(logged, Blocks.OAK_SLAB.defaultBlockState().setValue(SlabBlock.WATERLOGGED, true));
        h.randomTick(SOIL);
        expectMoisture(h, 7);
        h.setBlock(logged, Blocks.AIR);
        h.setBlock(SOIL.above(), Blocks.WHEAT);
        for (int i = 6; i >= 0; i--) {
            h.randomTick(SOIL);
            expectMoisture(h, i);
        }
        h.randomTick(SOIL);
        expectMoisture(h, 0);
        h.setBlock(SOIL.above(), Blocks.AIR);
        h.randomTick(SOIL);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        h.succeed();
    }

    private static void conversionDisplaces(GameTestHelper h) {
        setMoisture(h, 0);
        var at = new Vec3(SOIL.getX() + 0.5, SOIL.getY() + 15d / 16, SOIL.getZ() + 0.5);
        var standing = h.spawnWithNoFreeWill(EntityTypes.ZOMBIE, at);
        var nearby = h.spawnWithNoFreeWill(EntityTypes.ZOMBIE, at.add(1.5, 0, 0));
        double y = standing.getY();
        double nearbyY = nearby.getY();
        h.randomTick(SOIL);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        h.assertTrue(Math.abs(standing.getY() - y - 1d / 16) < 1e-6, "dry conversion must lift the entity by 1/16 block");
        h.assertTrue(nearby.getY() == nearbyY, "conversion must not lift disjoint entities");
        h.succeed();
    }

    private static void scheduledConversions(GameTestHelper h) {
        var path = SOIL.east(4);
        setMoisture(h, 7);
        h.setBlock(path, Blocks.DIRT_PATH);
        for (var site : new BlockPos[]{SOIL, path}) {
            h.setBlock(site.above(), Blocks.STONE);
            h.setBlock(site.above(), Blocks.AIR);
        }
        h.succeedOnTickWhen(1, () -> {
            expectMoisture(h, 7);
            h.assertBlockPresent(Blocks.DIRT, path);
        });
    }

    private static void trampleDisplaces(GameTestHelper h) {
        setMoisture(h, 7);
        var at = new Vec3(SOIL.getX() + 0.5, SOIL.getY() + 15d / 16, SOIL.getZ() + 0.5);
        var chicken = h.spawnWithNoFreeWill(EntityTypes.CHICKEN, at);
        var zombie = h.spawnWithNoFreeWill(EntityTypes.ZOMBIE, at);
        var level = h.getLevel();
        var rules = level.getGameRules();
        var prior = rules.get(GameRules.MOB_GRIEFING);
        var pos = h.absolutePos(SOIL);
        var farm = h.getBlockState(SOIL);
        try {
            rules.set(GameRules.MOB_GRIEFING, true, level.getServer());
            Blocks.FARMLAND.fallOn(level, farm, pos, chicken, 1.5);
            expectMoisture(h, 7);
            Blocks.FARMLAND.fallOn(level, farm, pos, zombie, 0.5);
            expectMoisture(h, 7);
            rules.set(GameRules.MOB_GRIEFING, false, level.getServer());
            Blocks.FARMLAND.fallOn(level, farm, pos, zombie, 1.5);
            expectMoisture(h, 7);
            rules.set(GameRules.MOB_GRIEFING, true, level.getServer());
            h.setBlock(SOIL.above(), Blocks.WHEAT);
            double y = zombie.getY();
            Blocks.FARMLAND.fallOn(level, farm, pos, zombie, 1.5);
            h.assertBlockPresent(Blocks.DIRT, SOIL);
            h.assertBlockPresent(Blocks.AIR, SOIL.above());
            h.assertTrue(Math.abs(zombie.getY() - y - 1d / 16) < 1e-6, "trample conversion must lift the entity");
        } finally {
            rules.set(GameRules.MOB_GRIEFING, prior, level.getServer());
        }
        h.succeed();
    }

    private static void use(GameTestHelper h, Player player, InteractionHand hand, Direction face, Item tool) {
        var pos = h.absolutePos(SOIL);
        player.setItemInHand(hand, new ItemStack(tool));
        var hit = new BlockHitResult(Vec3.atCenterOf(pos), face, pos, false);
        tool.useOn(new UseOnContext(player, hand, hit));
    }

    record Transform(Item tool, Block before, Block after) {}

    private static void toolShieldPriority(GameTestHelper h) {
        var player = h.makeMockPlayer(GameType.SURVIVAL);
        var main = InteractionHand.MAIN_HAND;
        var off = InteractionHand.OFF_HAND;
        var copper = BuiltInRegistries.BLOCK.getValue(Identifier.withDefaultNamespace("copper_block"));
        var waxed = BuiltInRegistries.BLOCK.getValue(Identifier.withDefaultNamespace("waxed_copper_block"));
        var oxidized = BuiltInRegistries.BLOCK.getValue(Identifier.withDefaultNamespace("exposed_copper"));
        var transforms = new Transform[]{
            new Transform(Items.IRON_HOE, Blocks.DIRT, Blocks.FARMLAND),
            new Transform(Items.IRON_AXE, Blocks.OAK_LOG, Blocks.STRIPPED_OAK_LOG),
            new Transform(Items.IRON_AXE, waxed, copper),
            new Transform(Items.IRON_AXE, oxidized, copper),
            new Transform(Items.IRON_SHOVEL, Blocks.GRASS_BLOCK, Blocks.DIRT_PATH)
        };
        for (Transform check : transforms) {
            h.setBlock(SOIL, check.before);
            player.setItemInHand(off, new ItemStack(Items.SHIELD));
            player.setShiftKeyDown(false);
            use(h, player, main, Direction.UP, check.tool);
            h.assertBlockPresent(check.before, SOIL);
            h.assertTrue(player.getItemInHand(main).getDamageValue() == 0, "blocked tool took durability damage");
            player.setShiftKeyDown(true);
            use(h, player, main, Direction.UP, check.tool);
            h.assertBlockPresent(check.after, SOIL);
            player.setShiftKeyDown(false);
            player.setItemInHand(off, new ItemStack(Items.STICK));
            h.setBlock(SOIL, check.before);
            use(h, player, main, Direction.UP, check.tool);
            h.assertBlockPresent(check.after, SOIL);
        }
        h.succeed();
    }

    private static void tillingConstraints(GameTestHelper h) {
        var player = h.makeMockPlayer(GameType.SURVIVAL);
        var main = InteractionHand.MAIN_HAND;
        var off = InteractionHand.OFF_HAND;
        h.setBlock(SOIL, Blocks.COARSE_DIRT);
        use(h, player, main, Direction.UP, Items.IRON_HOE);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        use(h, player, main, Direction.DOWN, Items.IRON_HOE);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        use(h, player, off, Direction.UP, Items.IRON_HOE);
        expectMoisture(h, 0);
        h.setBlock(SOIL, Blocks.ROOTED_DIRT);
        h.setBlock(SOIL.above(), Blocks.STONE);
        use(h, player, main, Direction.UP, Items.IRON_HOE);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        h.assertItemEntityPresent(Items.HANGING_ROOTS, SOIL.above(), 2);
        use(h, player, main, Direction.UP, Items.IRON_HOE);
        h.assertBlockPresent(Blocks.DIRT, SOIL);
        h.succeed();
    }
}
