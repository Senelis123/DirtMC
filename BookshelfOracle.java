import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.ChiseledBookShelfBlock;
import net.minecraft.world.level.block.ComparatorBlock;
import net.minecraft.world.level.block.entity.ChiseledBookShelfBlockEntity;
import net.minecraft.world.level.block.entity.ComparatorBlockEntity;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

public final class BookshelfOracle {
    private static ResourceKey<Consumer<GameTestHelper>> key(String name) {
        return ResourceKey.create(Registries.TEST_FUNCTION, Identifier.fromNamespaceAndPath("dirtmc", name));
    }
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> {
            add.accept(key("bookshelf_faces_slots_and_held_item"), BookshelfOracle::slots);
            add.accept(key("bookshelf_comparator_retains_last_used_slot"), BookshelfOracle::comparator);
        });
        net.minecraft.gametest.Main.main(args);
    }
    private static BlockHitResult hit(BlockPos pos, Direction face, double u, double y) {
        var delta = switch (face) {
            case NORTH -> new Vec3(1-u,y,0);
            case SOUTH -> new Vec3(u,y,1);
            case WEST -> new Vec3(0,y,u);
            case EAST -> new Vec3(1,y,1-u);
            default -> throw new IllegalArgumentException();
        };
        return new BlockHitResult(new Vec3(pos.getX(),pos.getY(),pos.getZ()).add(delta),face,pos,false);
    }
    private static void slots(GameTestHelper h) {
        var world=h.getLevel();
        var p=h.makeMockServerPlayerInLevel();
        p.setGameMode(GameType.SURVIVAL);
        var loc=new BlockPos(6,2,6);
        var abs=h.absolutePos(loc);
        for (var face : new Direction[]{Direction.NORTH,Direction.SOUTH,Direction.WEST,Direction.EAST}) {
            h.setBlock(loc,Blocks.AIR);
            h.setBlock(loc,Blocks.CHISELED_BOOKSHELF.defaultBlockState().setValue(ChiseledBookShelfBlock.FACING,face));
            var entity=h.getBlockEntity(loc,ChiseledBookShelfBlockEntity.class);
            h.assertTrue(entity.getLastInteractedSlot()==-1,"untouched shelf reports no slot");
            var sideItem=new ItemStack(Items.BOOK,2);
            var side=world.getBlockState(abs).useItemOn(sideItem,world,p,InteractionHand.MAIN_HAND,hit(abs,face.getOpposite(),0.5,0.75));
            h.assertTrue(side==InteractionResult.PASS && sideItem.getCount()==2 && entity.isEmpty(),"back face passes without insertion");
            for (int i=0;i<6;i++) {
                var point=hit(abs,face,(i%3+0.5)/3.0,i<3?0.75:0.25);
                var state=world.getBlockState(abs);
                var book=new ItemStack(Items.BOOK,2);
                h.assertTrue(state.useItemOn(book,world,p,InteractionHand.MAIN_HAND,point)==InteractionResult.SUCCESS && book.getCount()==1,"survival inserts one book into slot "+i);
                h.assertTrue(entity.getItem(i).is(Items.BOOK)&&entity.getItem(i).getCount()==1,"book occupies target slot "+i);
                var after=world.getBlockState(abs);
                h.assertTrue(after.getValue(ChiseledBookShelfBlock.SLOT_OCCUPIED_PROPERTIES.get(i)),"slot state marked occupied "+i);
                h.assertTrue(after.getAnalogOutputSignal(world,abs,face)==i+1,"analog strength follows last touched slot "+i);
            }
            var last=hit(abs,face,5.0/6,0.25);
            var state=world.getBlockState(abs);
            var extra=new ItemStack(Items.ENCHANTED_BOOK);
            h.assertTrue(state.useItemOn(extra,world,p,InteractionHand.MAIN_HAND,last)==InteractionResult.TRY_WITH_EMPTY_HAND && extra.getCount()==1,"occupied slot defers rather than replacing");
            h.assertTrue(state.useWithoutItem(world,p,last)==InteractionResult.SUCCESS,"empty-hand fallback retrieves existing book");
            var after=world.getBlockState(abs);
            h.assertTrue(entity.getItem(5).isEmpty() && !after.getValue(ChiseledBookShelfBlock.SLOT_OCCUPIED_PROPERTIES.get(5)),"retrieval clears occupancy");
            h.assertTrue(after.getAnalogOutputSignal(world,abs,face)==6,"emptied last-used slot still reports six");
            h.assertTrue(after.useWithoutItem(world,p,last)==InteractionResult.CONSUME,"empty front slot consumes action without change");
        }
        h.succeed();
    }
    private static void comparator(GameTestHelper h) {
        var loc=new BlockPos(6,2,6);
        var output=loc.south();
        var world=h.getLevel();
        var abs=h.absolutePos(loc);
        var p=h.makeMockServerPlayerInLevel();
        p.setGameMode(GameType.SURVIVAL);
        h.setBlock(output.below(),Blocks.STONE);
        h.setBlock(loc,Blocks.CHISELED_BOOKSHELF.defaultBlockState().setValue(ChiseledBookShelfBlock.FACING,Direction.SOUTH));
        h.setBlock(output,Blocks.COMPARATOR.defaultBlockState().setValue(ComparatorBlock.FACING,Direction.NORTH));
        var last=hit(abs,Direction.SOUTH,5.0/6,0.25);
        h.assertTrue(h.getBlockEntity(output,ComparatorBlockEntity.class).getOutputSignal()==0,"untouched shelf initially has no comparator signal");
        world.getBlockState(abs).useItemOn(new ItemStack(Items.BOOK),world,p,InteractionHand.MAIN_HAND,last);
        h.startSequence()
          .thenWaitUntil(() -> h.assertTrue(h.getBlockEntity(output,ComparatorBlockEntity.class).getOutputSignal()==6,"comparator reads slot six"))
          .thenExecute(() -> world.getBlockState(abs).useWithoutItem(world,p,last))
          .thenExecuteAfter(4,() -> h.assertTrue(h.getBlockEntity(output,ComparatorBlockEntity.class).getOutputSignal()==6,"output remains after taking final book"))
          .thenExecute(() -> world.getBlockState(abs).useItemOn(new ItemStack(Items.BOOK),world,p,InteractionHand.MAIN_HAND,hit(abs,Direction.SOUTH,0.1,0.75)))
          .thenWaitUntil(() -> h.assertTrue(h.getBlockEntity(output,ComparatorBlockEntity.class).getOutputSignal()==1,"different touched slot updates comparator"))
          .thenSucceed();
    }
}
