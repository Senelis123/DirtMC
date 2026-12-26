import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.SectionPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.entity.ShulkerBoxBlockEntity;
import net.minecraft.world.level.gameevent.BlockPositionSource;
import net.minecraft.world.level.gameevent.GameEvent;
import net.minecraft.world.level.gameevent.GameEventListener;
import net.minecraft.world.level.gameevent.PositionSource;
import net.minecraft.world.phys.Vec3;

public final class ShulkerOracle {
    private static final BlockPos SITE = new BlockPos(5, 4, 5);

    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "shulker_box_viewer_events")),
            ShulkerOracle::viewerEvents));
        net.minecraft.gametest.Main.main(args);
    }

    private record Observation(Holder<GameEvent> event, Entity who, Vec3 at) {}

    private static void viewerEvents(GameTestHelper h) {
        h.setBlock(SITE, Blocks.SHULKER_BOX);
        var box = h.getBlockEntity(SITE, ShulkerBoxBlockEntity.class);
        var first = h.makeMockServerPlayer(GameType.SURVIVAL);
        var second = h.makeMockServerPlayer(GameType.SURVIVAL);
        var spectator = h.makeMockServerPlayer(GameType.SPECTATOR);
        var seen = new ArrayList<Observation>();
        var at = h.absolutePos(SITE);
        var listener = new GameEventListener() {
            public PositionSource getListenerSource() { return new BlockPositionSource(at); }
            public int getListenerRadius() { return 2; }
            public boolean handleGameEvent(ServerLevel level, Holder<GameEvent> event, GameEvent.Context context, Vec3 where) {
                if (event != GameEvent.CONTAINER_OPEN && event != GameEvent.CONTAINER_CLOSE) return false;
                seen.add(new Observation(event, context.sourceEntity(), where));
                return true;
            }
        };
        var level = h.getLevel();
        var registry = level.getChunkAt(at).getListenerRegistry(SectionPos.blockToSectionCoord(at.getY()));
        registry.register(listener);
        try {
            box.startOpen(first);
            box.startOpen(second);
            box.startOpen(spectator);
            box.stopOpen(first);
            box.stopOpen(spectator);
            box.stopOpen(second);
            h.assertTrue(seen.equals(List.of(
                new Observation(GameEvent.CONTAINER_OPEN, first, Vec3.atCenterOf(at)),
                new Observation(GameEvent.CONTAINER_CLOSE, second, Vec3.atCenterOf(at)))),
                "expected exactly one opening with first viewer and one closing with last viewer, both from box center, got " + seen);
        } finally {
            registry.unregister(listener);
        }
        h.succeed();
    }
}
