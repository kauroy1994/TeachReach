import sources from "./generated/sources.json";
import postings from "./generated/search.json";
import { createTutor } from "./service.mjs";
import { TutorBudget as Budget } from "./budget.mjs";
import { runQueue } from "./board.mjs";

const handler=createTutor(sources,postings);
export class TutorBudget extends Budget {
  constructor(ctx,env){
    super(ctx,env);
    this.env=env;
  }
  async alarm(){
    if(this.sql.exec("SELECT name FROM sqlite_master WHERE type='table' AND name='proposals'").toArray().length){
      return runQueue(this.storage,job=>handler.draft(this.env,job));
    }
    return super.alarm();
  }
}
export default {fetch:handler};
