*KEYWORD
$ Self-owned isolated order control, 6 nodes and no elements.
*NODE
11,0,0,0
37,1,0,0
89,2,0,0
121,3,0,0
200,4,0,0
260,5,0,0
*SET_NODE_LIST
       501
       260        11       121       200        37        89
*SET_NODE_LIST
       101
       121        37
*SET_NODE_LIST_GENERATE
       202
         0       100
*SET_NODE_ADD
       303
       101       202
*SET_NODE_ADD
       304
       202       101
*SET_NODE_LIST
       305
       121        37        11        89
*END
