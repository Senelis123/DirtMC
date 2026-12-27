import java.util.function.Consumer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.gametest.framework.GameTestHelper;
import net.minecraft.gametest.framework.TestFunctionLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.decoration.ArmorStand;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.Enchantments;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.gamerules.GameRules;

public final class ArmorStandEquipmentOracle {
    public static void main(String[] args) throws Exception {
        TestFunctionLoader.registerLoader(add -> add.accept(
            ResourceKey.<Consumer<GameTestHelper>>create(Registries.TEST_FUNCTION,
                Identifier.fromNamespaceAndPath("dirtmc", "armor_stand_break_equipment")),
            ArmorStandEquipmentOracle::test));
        net.minecraft.gametest.Main.main(args);
    }
    private static ArmorStand place(GameTestHelper h, BlockPos loc) {
        h.setBlock(loc.below(), Blocks.STONE);
        var at=h.absolutePos(loc);
        var stand=new ArmorStand(h.getLevel(), at.getX()+0.5,at.getY(),at.getZ()+0.5);
        stand.setShowArms(true);
        h.assertTrue(h.getLevel().addFreshEntity(stand),"fixture armor stand spawned");
        return stand;
    }
    private static void test(GameTestHelper h) {
        var level=h.getLevel();
        var source=level.damageSources();
        var player=h.makeMockServerPlayerInLevel();
        player.setGameMode(GameType.SURVIVAL);
        var survivalPos=new BlockPos(3,3,3);
        var stand=place(h,survivalPos);
        stand.setItemSlot(EquipmentSlot.MAINHAND,new ItemStack(Items.WOODEN_SWORD));
        stand.setItemSlot(EquipmentSlot.OFFHAND,new ItemStack(Items.SHIELD));
        stand.setItemSlot(EquipmentSlot.HEAD,new ItemStack(Items.IRON_HELMET));
        var vanish=new ItemStack(Items.GOLDEN_BOOTS);
        vanish.enchant(level.registryAccess().lookupOrThrow(Registries.ENCHANTMENT).getOrThrow(Enchantments.VANISHING_CURSE),1);
        stand.setItemSlot(EquipmentSlot.FEET,vanish);
        double close=2.0;
        h.runAfterDelay(7, () -> {
            h.assertTrue(stand.hurtServer(level,source.playerAttack(player),1.0F)&&!stand.isRemoved(),"first survival hit wobbles the stand");
            h.assertItemEntityNotPresent(Items.IRON_HELMET,survivalPos,close);
            h.assertTrue(stand.hurtServer(level,source.playerAttack(player),1.0F)&&stand.isRemoved(),"second survival hit breaks the stand");
            h.assertItemEntityCountIs(Items.ARMOR_STAND,survivalPos,close,1);
            h.assertItemEntityCountIs(Items.WOODEN_SWORD,survivalPos.above(),close,1);
            h.assertItemEntityCountIs(Items.SHIELD,survivalPos.above(),close,1);
            h.assertItemEntityCountIs(Items.IRON_HELMET,survivalPos.above(),close,1);
            h.assertItemEntityNotPresent(Items.GOLDEN_BOOTS,survivalPos,close);

            var burnPos=new BlockPos(10,3,3);
            var burned=place(h,burnPos);
            burned.setItemSlot(EquipmentSlot.CHEST,new ItemStack(Items.LEATHER_CHESTPLATE));
            burned.setHealth(4.5F);
            h.assertTrue(!burned.hurtServer(level,source.onFire(),1.0F)&&burned.isRemoved(),"lethal fire breaks stand");
            h.assertItemEntityCountIs(Items.LEATHER_CHESTPLATE,burnPos.above(),close,1);
            h.assertItemEntityNotPresent(Items.ARMOR_STAND,burnPos,close);

            player.setGameMode(GameType.CREATIVE);
            var creativePos=new BlockPos(3,3,10);
            var creative=place(h,creativePos);
            creative.setItemSlot(EquipmentSlot.HEAD,new ItemStack(Items.DIAMOND_HELMET));
            h.assertTrue(creative.hurtServer(level,source.playerAttack(player),1.0F)&&creative.isRemoved(),"creative hit immediately discards stand");
            h.assertItemEntityNotPresent(Items.ARMOR_STAND,creativePos,close);
            h.assertItemEntityNotPresent(Items.DIAMOND_HELMET,creativePos,close);

            var disabledPos=new BlockPos(10,3,10);
            var disabled=place(h,disabledPos);
            disabled.setItemSlot(EquipmentSlot.LEGS,new ItemStack(Items.DIAMOND_LEGGINGS));
            disabled.setHealth(4.5F);
            var rules=level.getGameRules();
            var old=rules.get(GameRules.BLOCK_DROPS);
            try {
                rules.set(GameRules.BLOCK_DROPS,false,level.getServer());
                h.assertTrue(!disabled.hurtServer(level,source.onFire(),1.0F)&&disabled.isRemoved(),"blockDrops false still breaks stand");
                h.assertItemEntityNotPresent(Items.DIAMOND_LEGGINGS,disabledPos,close);
            } finally {
                rules.set(GameRules.BLOCK_DROPS,old,level.getServer());
            }
            h.succeed();
        });
    }
}
