import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.decoration.Cushion;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Blocks;

public final class CushionOracle {
    private static final BlockPos SITE = new BlockPos(5, 4, 5);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "cushion_get_up_sound")),
            CushionOracle::cushionGetUp));
        net.minecraft.gametest.Main.main(args);
    }

    private static final class SoundCushion extends Cushion {
        final List<SoundEvent> heard = new ArrayList<>();
        SoundCushion(Level level) { super(EntityTypes.CUSHION, level); }
        @Override public void playSound(SoundEvent event, float volume, float pitch) {
            if (event == SoundEvents.CUSHION_GET_UP && volume == 1.0F && pitch == 1.0F) heard.add(event);
        }
    }

    private static void cushionGetUp(GameTestHelper h) {
        h.setBlock(SITE.below(), Blocks.STONE);
        var cushion = new SoundCushion(h.getLevel());
        var at = h.absolutePos(SITE);
        cushion.setPos(at.getX() + 0.5, at.getY(), at.getZ() + 0.5);
        var first = h.makeMockPlayer(GameType.SURVIVAL);
        h.assertTrue(first.startRiding(cushion, true, false), "expected mock passenger to mount");
        h.assertTrue(cushion.heard.isEmpty(), "mount emitted get-up sound");
        first.stopRiding();
        first.stopRiding();
        h.assertTrue(cushion.heard.equals(List.of(SoundEvents.CUSHION_GET_UP)),
            "expected exactly one get-up sound for the live cushion dismount");
        cushion.setSilent(true);
        var second = h.makeMockPlayer(GameType.SURVIVAL);
        h.assertTrue(second.startRiding(cushion, true, false), "expected second passenger to mount");
        second.stopRiding();
        h.assertTrue(cushion.heard.size() == 1, "silent cushion emitted get-up sound");
        cushion.setSilent(false);
        var third = h.makeMockPlayer(GameType.SURVIVAL);
        h.assertTrue(third.startRiding(cushion, true, false), "expected third passenger to mount");
        cushion.discard();
        h.assertTrue(third.getVehicle() == null, "removed cushion retained a rider");
        h.assertTrue(cushion.heard.size() == 1, "discarding the cushion emitted get-up sound");
        h.succeed();
    }
}
