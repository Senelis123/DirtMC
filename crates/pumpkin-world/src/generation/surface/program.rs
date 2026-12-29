//! Compiled form of a surface material rule tree.
//!
//! The rule tree is walked once per non-air block of every column, so the recursive interpreter in
//! `rule.rs` pays for a function call and a match at every node of the tree, for every block. This
//! module compiles the same tree once per rule set into a flat instruction array that a loop walks,
//! with the branch targets resolved up front. The semantics are identical to the interpreter.

use std::collections::HashMap;
use std::sync::{Arc, LazyLock, Mutex};

use pumpkin_data::BlockState;
use pumpkin_data::material_rule::{
    ConditionMaterialRule, MaterialCondition, MaterialRule, OreVeinMaterialRule, SequenceMaterialRule,
};

use super::{MaterialRuleContext, test_condition};
use crate::ProtoChunk;
use crate::generation::noise::router::surface_height_sampler::SurfaceHeightEstimateSampler;

pub enum Op {
    Cond { cond: u32, if_true: u32, if_false: u32 },
    Emit { state: &'static BlockState },
    OreVein { rule: u32, if_true: u32, if_false: u32 },
    Badlands,
    Fail,
}

pub struct Program {
    ops: Vec<Op>,
    conds: Vec<&'static MaterialCondition>,
    ore_veins: Vec<&'static OreVeinMaterialRule>,
    entry: u32,
}

struct Builder {
    ops: Vec<Op>,
    conds: Vec<&'static MaterialCondition>,
    ore_veins: Vec<&'static OreVeinMaterialRule>,
}

impl Builder {
    fn push(&mut self, op: Op) -> u32 {
        self.ops.push(op);
        (self.ops.len() - 1) as u32
    }

    fn compile(&mut self, rule: &'static MaterialRule, fail: u32) -> u32 {
        match rule {
            MaterialRule::Block(block) => self.push(Op::Emit {
                state: block.result_state,
            }),
            MaterialRule::Badlands(_) => self.push(Op::Badlands),
            MaterialRule::OreVein(ore_vein) => {
                let index = self.ore_veins.len() as u32;
                self.ore_veins.push(ore_vein);
                self.push(Op::OreVein {
                    rule: index,
                    if_true: u32::MAX,
                    if_false: fail,
                })
            }
            MaterialRule::Condition(condition) => self.compile_condition(condition, fail),
            MaterialRule::Sequence(sequence) => self.compile_sequence(sequence, fail),
        }
    }

    fn compile_condition(&mut self, condition: &'static ConditionMaterialRule, fail: u32) -> u32 {
        let then_entry = self.compile(condition.then_run, fail);
        let index = self.conds.len() as u32;
        self.conds.push(&condition.if_true);
        self.push(Op::Cond {
            cond: index,
            if_true: then_entry,
            if_false: fail,
        })
    }

    fn compile_sequence(&mut self, sequence: &'static SequenceMaterialRule, fail: u32) -> u32 {
        let mut next = fail;
        for child in sequence.sequence.iter().rev() {
            next = self.compile(child, next);
        }
        next
    }
}

impl Program {
    fn compile(rule: &'static MaterialRule) -> Self {
        let mut builder = Builder {
            ops: Vec::new(),
            conds: Vec::new(),
            ore_veins: Vec::new(),
        };
        let fail = builder.push(Op::Fail);
        let entry = builder.compile(rule, fail);
        Self {
            ops: builder.ops,
            conds: builder.conds,
            ore_veins: builder.ore_veins,
            entry,
        }
    }

    pub fn apply(
        &self,
        chunk: &mut ProtoChunk,
        context: &mut MaterialRuleContext,
        surface_height_estimate_sampler: &mut SurfaceHeightEstimateSampler,
    ) -> Option<&'static BlockState> {
        let mut pc = self.entry;
        loop {
            match &self.ops[pc as usize] {
                Op::Emit { state } => return Some(state),
                Op::Badlands => {
                    return Some(context.terrain_builder.get_terracotta_block(
                        context.block_pos_x,
                        context.block_pos_y,
                        context.block_pos_z,
                    ));
                }
                Op::Fail => return None,
                Op::OreVein {
                    rule,
                    if_true,
                    if_false,
                } => {
                    let applied = context.try_apply_ore_vein(self.ore_veins[*rule as usize]);
                    if applied.is_some() {
                        if *if_true == u32::MAX {
                            return applied;
                        }
                        pc = *if_true;
                    } else {
                        pc = *if_false;
                    }
                }
                Op::Cond {
                    cond,
                    if_true,
                    if_false,
                } => {
                    let holds = test_condition(
                        self.conds[*cond as usize],
                        chunk,
                        context,
                        surface_height_estimate_sampler,
                    );
                    pc = if holds { *if_true } else { *if_false };
                }
            }
        }
    }
}

static PROGRAMS: LazyLock<Mutex<HashMap<usize, Arc<Program>>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));

pub fn program_for(rule: &'static MaterialRule) -> Arc<Program> {
    let key = rule as *const MaterialRule as usize;
    let mut programs = PROGRAMS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    if let Some(program) = programs.get(&key) {
        return program.clone();
    }
    let program = Arc::new(Program::compile(rule));
    programs.insert(key, program.clone());
    program
}
