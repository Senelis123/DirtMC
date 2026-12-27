import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.ChiseledBookShelfBlock;
import net.minecraft.world.level.block.HopperBlock;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.HopperBlockEntity;
import net.minecraft.world.level.block.entity.ChiseledBookShelfBlockEntity;

public final class BookshelfHopperOracle {
    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
    }
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("bookshelf_hopper_and_last_slot_codec"), BookshelfHopperOracle::hopperAndCodec);
        });
        net.minecraft.gametest.Main.main(args);
    }
    private static void hopperAndCodec(GameTestHelper h) {
        var loc = new BlockPos(6, 3, 6);
        var feed = loc.above();
        var drain = loc.below();
        var level = h.getLevel();
        var abs = h.absolutePos(loc);
        h.setBlock(loc, Blocks.CHISELED_BOOKSHELF.defaultBlockState().setValue(ChiseledBookShelfBlock.FACING, Direction.SOUTH));
        h.setBlock(feed, Blocks.HOPPER.defaultBlockState().setValue(HopperBlock.FACING, Direction.DOWN));
        var shelf = h.getBlockEntity(loc, ChiseledBookShelfBlockEntity.class);
        var supply = h.getBlockEntity(feed, HopperBlockEntity.class);
        supply.setItem(0, new ItemStack(Items.DIRT));
        h.startSequence()
         .thenExecuteAfter(12, () -> {
             h.assertTrue(shelf.isEmpty() && supply.getItem(0).is(Items.DIRT), "feed hopper cannot insert dirt");
             h.assertTrue(shelf.getLastInteractedSlot() == -1, "rejected hopper item leaves last slot untouched");
             supply.setItem(0, new ItemStack(Items.BOOK, 2));
         })
         .thenWaitUntil(() -> h.assertTrue(shelf.getItem(0).getCount() == 1 && shelf.getItem(1).getCount() == 1, "hopper puts one book into each of the first two slots"))
         .thenExecute(() -> {
             h.assertTrue(supply.getItem(0).isEmpty(), "exactly two books leave the feed");
             h.setBlock(feed, Blocks.AIR);
             h.assertTrue(shelf.getLastInteractedSlot() == 1 && level.getBlockState(abs).getAnalogOutputSignal(level, abs, Direction.SOUTH) == 2, "feeding touches slot two");
             h.setBlock(drain, Blocks.HOPPER.defaultBlockState().setValue(HopperBlock.FACING, Direction.DOWN));
         })
         .thenWaitUntil(() -> h.assertTrue(shelf.isEmpty() && h.getBlockEntity(drain, HopperBlockEntity.class).getItem(0).getCount() == 2, "lower hopper takes exactly two books"))
         .thenExecute(() -> {
             var state = level.getBlockState(abs);
             h.assertTrue(state.getAnalogOutputSignal(level, abs, Direction.SOUTH) == 2, "the final extracted slot remains the output");
             var nbt = shelf.saveWithFullMetadata(level.registryAccess());
             var restored = BlockEntity.loadStatic(abs, state, nbt, level.registryAccess());
             h.assertTrue(restored instanceof ChiseledBookShelfBlockEntity, "saved bookshelf decodes");
             h.assertTrue(((ChiseledBookShelfBlockEntity)restored).isEmpty() && ((ChiseledBookShelfBlockEntity)restored).getLastInteractedSlot() == 1, "codec preserves slot two even with empty inventory");
             level.setBlockEntity(restored);
             h.assertTrue(state.getAnalogOutputSignal(level, abs, Direction.SOUTH) == 2, "decoded empty shelf keeps output two");
         }).thenSucceed();
    }
}
