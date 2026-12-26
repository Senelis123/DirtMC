import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.IntArrayTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.VaultBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.vault.VaultBlockEntity;
import net.minecraft.world.level.block.entity.vault.VaultState;

public final class VaultOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "vault_resumes_saved_ejection")),
            VaultOracle::resumesSavedEjection));
        net.minecraft.gametest.Main.main(args);
    }

    private static CompoundTag item(String id, int count) {
        var tag = new CompoundTag();
        tag.putString("id", id);
        tag.putInt("count", count);
        return tag;
    }

    private static CompoundTag server(GameTestHelper h, VaultBlockEntity vault) {
        return vault.saveWithFullMetadata(h.getLevel().registryAccess()).getCompoundOrEmpty("server_data");
    }

    private static void resumesSavedEjection(GameTestHelper h) {
        var level = h.getLevel();
        var relative = new BlockPos(6, 4, 6);
        var where = h.absolutePos(relative);
        var state = Blocks.VAULT.defaultBlockState().setValue(VaultBlock.STATE, VaultState.EJECTING);
        h.setBlock(relative, state);
        var old = h.getBlockEntity(relative, VaultBlockEntity.class);
        var nbt = old.saveWithFullMetadata(level.registryAccess());
        var data = new CompoundTag();
        var players = new ListTag();
        players.add(new IntArrayTag(new int[]{0, 0, 0, 7}));
        players.add(new IntArrayTag(new int[]{0, 0, 0, 8}));
        data.put("rewarded_players", players);
        data.putLong("state_updating_resumes_at", level.getGameTime() + 8);
        var queue = new ListTag();
        queue.add(item("minecraft:emerald", 2));
        queue.add(item("minecraft:diamond", 1));
        data.put("items_to_eject", queue);
        data.putInt("total_ejections_needed", 2);
        nbt.put("server_data", data);
        var loaded = BlockEntity.loadStatic(where, state, nbt, level.registryAccess());
        h.assertTrue(loaded instanceof VaultBlockEntity, "vault should load from the saved NBT");
        var vault = (VaultBlockEntity) loaded;
        level.setBlockEntity(vault);
        var loadedServer = server(h, vault);
        h.assertTrue(players.equals(loadedServer.getListOrEmpty("rewarded_players")), "ordered rewarded UUIDs persisted");
        h.assertTrue(queue.equals(loadedServer.getListOrEmpty("items_to_eject")), "ordered item queue persisted");
        h.assertTrue(!vault.getUpdateTag(level.registryAccess()).contains("server_data"), "private server data is not synced");
        h.runAfterDelay(6, () -> h.assertTrue(
            server(h, vault).getListOrEmpty("items_to_eject").size() == 2, "nothing ejected before the saved deadline"));
        h.runAfterDelay(10, () -> {
            var remaining = server(h, vault).getListOrEmpty("items_to_eject");
            h.assertTrue(remaining.size() == 1 && remaining.getCompoundOrEmpty(0).getStringOr("id", "").equals("minecraft:emerald"),
                "first ejection uses the tail, leaving the emerald stack");
        });
        h.runAfterDelay(26, () -> h.assertTrue(
            server(h, vault).getListOrEmpty("items_to_eject").size() == 1, "the second item waits for its own interval"));
        h.runAfterDelay(30, () -> {
            h.assertTrue(server(h, vault).getListOrEmpty("items_to_eject").isEmpty(), "second item ejected");
            h.assertTrue(level.getBlockState(where).getValue(VaultBlock.STATE) == VaultState.EJECTING, "state remains ejecting during its final delay");
        });
        h.runAfterDelay(51, () -> {
            h.assertTrue(level.getBlockState(where).getValue(VaultBlock.STATE) == VaultState.INACTIVE, "returns to inactive with no eligible players");
            h.assertTrue(players.equals(server(h, vault).getListOrEmpty("rewarded_players")), "ejection preserves rewarded player IDs");
            h.succeed();
        });
    }
}
