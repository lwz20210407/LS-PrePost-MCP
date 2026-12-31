$ the same physical plate can occur twice
*NODE
1,0,0,0
2,1,0,0
3,1,1,0
4,0,1,0
*ELEMENT_SHELL
1,1,1,2,3,4
*PART
plate
1,1,1
*SECTION_SHELL
1,2
1,1,1,1
*MAT_ELASTIC
1,1,100,0.3
