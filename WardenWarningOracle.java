import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.Pose;
import net.minecraft.world.entity.monster.warden.WardenSpawnTracker;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.SculkShriekerBlock;
import net.minecraft.world.level.block.entity.SculkShriekerBlockEntity;
import net.minecraft.world.phys.Vec3;

public final class WardenWarningOracle {
    private static final BlockPos SHRIEKER = new BlockPos(7, 4, 7);
    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
    }
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("warning_sync_and_cooldown"), WardenWarningOracle::warning);
            add.accept(key("fourth_warning_summons_warden_after_90_ticks"), WardenWarningOracle::summon);
        });
        net.minecraft.gametest.Main.main(args);
    }
    private static void warning(GameTestHelper h) {
        var world = h.getLevel();
        var pos = h.absolutePos(SHRIEKER);
        var center = Vec3.atCenterOf(pos);
        var trigger = h.makeMockServerPlayerInLevel();
        var nearby = h.makeMockServerPlayerInLevel();
        var boundary = h.makeMockServerPlayerInLevel();
        trigger.setPos(center.add(2, 0, 0));
        nearby.setPos(center.add(15.75, 0, 0));
        boundary.setPos(center.add(16, 0, 0));
        trigger.getWardenSpawnTracker().setWarningLevel(1);
        nearby.getWardenSpawnTracker().setWarningLevel(2);
        boundary.getWardenSpawnTracker().setWarningLevel(4);
        h.assertTrue(WardenSpawnTracker.tryWarn(world, pos, trigger).orElse(-1) == 3, "take highest strictly inside 16 blocks");
        h.assertTrue(nearby.getWardenSpawnTracker().getWarningLevel() == 3, "nearby receives shared warning");
        h.assertTrue(boundary.getWardenSpawnTracker().getWarningLevel() == 4, "exact boundary retains independent warning");
        for (int i = 0; i < 199; i++) {
            trigger.getWardenSpawnTracker().tick();
            nearby.getWardenSpawnTracker().tick();
        }
        h.assertTrue(WardenSpawnTracker.tryWarn(world, pos, trigger).isEmpty(), "still blocked after 199 ticks");
        trigger.getWardenSpawnTracker().tick();
        h.assertTrue(WardenSpawnTracker.tryWarn(world, pos, trigger).isEmpty(), "nearby cooldown also blocks");
        nearby.getWardenSpawnTracker().tick();
        h.assertTrue(WardenSpawnTracker.tryWarn(world, pos, trigger).orElse(-1) == 4, "both cooldowns expired after 200 ticks");
        var decay = new WardenSpawnTracker(0, 4, 0);
        for (int i = 0; i < 12000; i++) decay.tick();
        h.assertTrue(decay.getWarningLevel() == 4, "no decay until 12000 completed ticks");
        decay.tick();
        h.assertTrue(decay.getWarningLevel() == 3, "next tick decreases the warning");
        h.succeed();
    }
    private static void summon(GameTestHelper h) {
        for(int x=-5; x<=5; x++) for(int z=-5; z<=5; z++)
            h.setBlock(SHRIEKER.offset(x,-1,z), Blocks.STONE);
        var world = h.getLevel();
        var player = h.makeMockServerPlayerInLevel();
        player.setPos(Vec3.atCenterOf(h.absolutePos(SHRIEKER)).add(0, 4, 0));
        player.getWardenSpawnTracker().setWarningLevel(3);
        h.setBlock(SHRIEKER, Blocks.SCULK_SHRIEKER.defaultBlockState().setValue(SculkShriekerBlock.CAN_SUMMON, true));
        var be = h.getBlockEntity(SHRIEKER, SculkShriekerBlockEntity.class);
        be.tryShriek(world, player);
        h.assertBlockProperty(SHRIEKER, SculkShriekerBlock.SHRIEKING, true);
        h.assertTrue(player.getWardenSpawnTracker().getWarningLevel() == 4, "fourth warning registered");
        h.startSequence().thenExecuteAfter(89, () -> {
            h.assertBlockProperty(SHRIEKER, SculkShriekerBlock.SHRIEKING, true);
            h.assertEntityNotPresent(EntityTypes.WARDEN);
        }).thenExecuteAfter(1, () -> {
            h.assertBlockProperty(SHRIEKER, SculkShriekerBlock.SHRIEKING, false);
            var warden = h.findOneEntity(EntityTypes.WARDEN);
            h.assertTrue(warden.getPose() == Pose.EMERGING, "spawn immediately starts emerging pose");
            player.getWardenSpawnTracker().reset();
            h.assertTrue(WardenSpawnTracker.tryWarn(world, h.absolutePos(SHRIEKER), player).isEmpty(), "nearby Warden blocks another warning");
        }).thenSucceed();
    }
}
